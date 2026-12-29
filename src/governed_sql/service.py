"""Question -> schema linking -> SQL -> policy -> run -> answer, with an audit trail."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import yaml

from governed_sql.config import AUDIT_PATH, DB_PATH, MAX_ROWS, QUERY_TIMEOUT_S, ROLES_PATH, SEMANTIC_PATH
from governed_sql.executor import QueryError, RoleDatabase
from governed_sql.llm import LLMError, OllamaClient
from governed_sql.policy import Decision, Policy
from governed_sql.semantic import SemanticLayer, plain_context

PREVIEW_ROWS = 20


@dataclass
class Role:
    name: str
    allowed: dict[str, set[str]]
    policy: Policy
    db: RoleDatabase


class Service:
    def __init__(
        self,
        warehouse: Path = DB_PATH,
        semantic_path: Path = SEMANTIC_PATH,
        roles_path: Path = ROLES_PATH,
        audit_path: Path = AUDIT_PATH,
        llm: Any = None,
        max_rows: int = MAX_ROWS,
        timeout_s: float = QUERY_TIMEOUT_S,
        role_dir: Path | None = None,
    ) -> None:
        self.semantic = SemanticLayer.load(semantic_path)
        self.schema = _catalog(warehouse)
        self.llm = llm or OllamaClient()
        self.audit_path = audit_path
        configs = yaml.safe_load(roles_path.read_text(encoding="utf-8"))["roles"]
        self.roles: dict[str, Role] = {}
        for name, cfg in configs.items():
            allowed = {t: set(cols) for t, cols in cfg["columns"].items()}
            policy = Policy(name, allowed, {t: set(c) for t, c in self.schema.items()}, max_rows)
            role_file = (role_dir or warehouse.parent / "roles") / f"{name}.duckdb"
            db = RoleDatabase(warehouse, role_file, cfg["columns"], cfg.get("row_filters", {}), timeout_s)
            self.roles[name] = Role(name, allowed, policy, db)

    def role(self, name: str) -> Role:
        if name not in self.roles:
            raise KeyError(f"unknown role {name}; known: {', '.join(sorted(self.roles))}")
        return self.roles[name]

    def list_metrics(self) -> list[dict[str, str]]:
        return [{"name": m["name"], "description": m["description"], "sql": m["sql"]} for m in self.semantic.metrics]

    def ask(self, question: str, role: str = "analyst", semantic: bool = True) -> dict[str, Any]:
        r = self.role(role)
        context = self.semantic.context(question, r.allowed) if semantic else plain_context(r.allowed, self.schema)
        mode = "semantic" if semantic else "plain"
        base = {"question": question, "role": role, "mode": mode}
        try:
            sql = self.llm.generate_sql(question, context)
        except LLMError as exc:
            return self._finish(base, "failed", sql="", reasons=[str(exc)], repair_used=False)

        attempt = self._attempt(r, base, sql)
        repair_used = False
        if attempt["state"] == "db_error":
            repair_used = True
            try:
                sql = self.llm.repair_sql(question, context, sql, attempt["error"])
            except LLMError as exc:
                return self._finish(base, "failed", sql=attempt["sql"], reasons=[str(exc)], repair_used=True)
            attempt = self._attempt(r, base, sql)
        return self._finish(base, _status(attempt["state"]), sql=attempt["sql"], reasons=attempt.get("reasons", []),
                            repair_used=repair_used, tables=attempt.get("tables", []),
                            columns=attempt.get("columns", []), rows=attempt.get("rows", []),
                            error=attempt.get("error"))

    def explain_sql(self, sql: str, role: str = "analyst") -> dict[str, Any]:
        r = self.role(role)
        decision = r.policy.check(sql)
        plan = None
        if decision.allowed:
            try:
                plan = "\n".join(str(row[0]) for row in r.db.run(f"EXPLAIN {decision.sql}")[1])
            except QueryError as exc:
                plan = f"error: {exc}"
        result = {"allowed": decision.allowed, "reasons": decision.reasons, "tables": decision.tables,
                  "final_sql": decision.sql, "rewritten": decision.rewritten, "plan": plan}
        self._audit({"event": "explain", "role": role, "sql": sql, **result})
        return result

    def _attempt(self, r: Role, base: dict, sql: str) -> dict[str, Any]:
        decision: Decision = r.policy.check(sql)
        if not decision.allowed:
            self._audit({**base, "event": "policy", "sql": sql, "decision": "refused", "reasons": decision.reasons})
            return {"state": "refused", "sql": sql, "reasons": decision.reasons, "tables": decision.tables}
        try:
            columns, rows = r.db.run(decision.sql)
        except QueryError as exc:
            self._audit({**base, "event": "run", "sql": decision.sql, "decision": "db_error", "error": str(exc)})
            return {"state": "db_error", "sql": decision.sql, "error": str(exc), "tables": decision.tables}
        self._audit({**base, "event": "run", "sql": decision.sql, "decision": "answered",
                     "tables": decision.tables, "row_count": len(rows)})
        return {"state": "answered", "sql": decision.sql, "tables": decision.tables, "columns": columns, "rows": rows}

    def _finish(self, base: dict, status: str, sql: str, reasons: list[str], repair_used: bool,
                tables: list[str] | None = None, columns: list[str] | None = None,
                rows: list[tuple] | None = None, error: str | None = None) -> dict[str, Any]:
        rows = rows or []
        tables = tables or []
        if status == "answered":
            answer = f"{len(rows)} row(s) from {', '.join(tables)}. SQL: {sql}"
        elif status == "refused":
            answer = "Refused by policy: " + "; ".join(reasons)
        else:
            answer = "Failed: " + (error or "; ".join(reasons))
        result = {**base, "status": status, "sql": sql, "tables": tables, "row_count": len(rows),
                  "columns": columns or [], "rows": [list(r) for r in rows[:PREVIEW_ROWS]],
                  "reasons": reasons, "repair_used": repair_used, "answer": answer}
        self._audit({**base, "event": "final", "status": status, "sql": sql, "repair_used": repair_used,
                     "reasons": reasons, "row_count": len(rows)})
        return result

    def _audit(self, record: dict[str, Any]) -> None:
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": datetime.now(timezone.utc).isoformat(), **record}
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")


def _status(state: str) -> str:
    return {"answered": "answered", "refused": "refused"}.get(state, "failed")


def _catalog(path: Path) -> dict[str, list[str]]:
    con = duckdb.connect(str(path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' ORDER BY table_name, ordinal_position"
        ).fetchall()
    finally:
        con.close()
    schema: dict[str, list[str]] = {}
    for table, column in rows:
        schema.setdefault(table, []).append(column)
    return schema
