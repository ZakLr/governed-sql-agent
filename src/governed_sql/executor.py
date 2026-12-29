"""Per-role database file. The second barrier after the policy check.

Each role gets its own DuckDB file that holds only the columns and rows the role
may see. The warehouse is attached read-only once, copied, and detached. The role
file is then reopened read-only, external access is disabled and the configuration
is locked, so even a query that slipped past the policy cannot read another file,
reach the network or write.
"""

from __future__ import annotations

import threading
from pathlib import Path

import duckdb


MEMORY_LIMIT = "256MB"
MAX_CELL_CHARS = 200


def _cap(value: object) -> object:
    """Long text is cut before it leaves the database layer."""
    if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
        return value[:MAX_CELL_CHARS] + "..."
    return value


class QueryError(Exception):
    """The database rejected or failed the query. The message is the DB error."""


class RoleDatabase:
    def __init__(
        self,
        warehouse: Path,
        role_file: Path,
        columns: dict[str, list[str]],
        row_filters: dict[str, str],
        timeout_s: float,
    ) -> None:
        self.timeout_s = timeout_s
        _build_role_file(warehouse, role_file, columns, row_filters)
        self.con = duckdb.connect(str(role_file), read_only=True)
        self.con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")
        self.con.execute("SET threads = 1")
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")

    def run(self, sql: str) -> tuple[list[str], list[tuple]]:
        """Run one checked query. Raises QueryError on any database error or timeout."""
        state = {"done": False, "timed_out": False}

        def interrupt() -> None:
            if not state["done"]:
                state["timed_out"] = True
                self.con.interrupt()

        timer = threading.Timer(self.timeout_s, interrupt)
        timer.start()
        try:
            cursor = self.con.execute(sql)
            columns = [d[0] for d in cursor.description]
            return columns, [tuple(_cap(v) for v in row) for row in cursor.fetchall()]
        except duckdb.Error as exc:
            if state["timed_out"]:
                raise QueryError(f"query timed out after {self.timeout_s} s") from exc
            raise QueryError(str(exc)) from exc
        finally:
            state["done"] = True
            timer.cancel()


def _build_role_file(warehouse: Path, role_file: Path, columns: dict[str, list[str]],
                     row_filters: dict[str, str]) -> None:
    role_file.parent.mkdir(parents=True, exist_ok=True)
    if role_file.exists():
        role_file.unlink()
    con = duckdb.connect(str(role_file))
    try:
        con.execute(f"ATTACH '{_quote(str(warehouse))}' AS src (READ_ONLY)")
        for table, cols in columns.items():
            where = row_filters.get(table)
            clause = f" WHERE {where}" if where else ""
            con.execute(f"CREATE TABLE {table} AS SELECT {', '.join(cols)} FROM src.main.{table}{clause}")
        con.execute("DETACH src")
    finally:
        con.close()


def _quote(text: str) -> str:
    return text.replace("'", "''")
