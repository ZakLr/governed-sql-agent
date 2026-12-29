"""Policy check on the parsed syntax tree (DuckDB json_serialize_sql).

Every column reference is resolved in its own scope (FROM sources, CTEs, derived
tables, correlated outer queries). A reference that cannot be resolved, is not
allowed for the role, or is a whole-row reference to a table with restricted
columns, refuses the query. Node types and function names are checked against
allow lists. Identifiers are compared case-insensitively, as DuckDB does.

This is the first line of defence. The role database (executor.py) holds only the
allowed columns, so a query that gets past this check still cannot return a
restricted value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import duckdb

# Exact node types seen in DuckDB's JSON AST for SELECT queries.
ALLOWED_NODE_TYPES = frozenset({
    "SELECT_NODE", "SET_OPERATION_NODE", "BASE_TABLE", "EMPTY", "JOIN", "SUBQUERY",
    "EXPRESSION_LIST_REF", "CONSTANT", "VALUE_CONSTANT", "COLUMN_REF", "FUNCTION", "STAR",
    "POSITIONAL_REFERENCE", "LIMIT_MODIFIER", "ORDER_MODIFIER", "DISTINCT_MODIFIER",
    "GROUP_BY_NODE", "TABLE_FUNCTION", "TYPE", "DESCENDING", "ASCENDING",
})
# Expression families (DuckDB ExpressionType names): comparisons, boolean logic, operators,
# CASE, window functions and ORDER BY terms.
ALLOWED_NODE_PREFIXES = ("COMPARE_", "CONJUNCTION_", "OPERATOR_", "CASE_", "WINDOW_", "ORDER_")
# Functions by name. Operators appear as functions too (for example "+").
ALLOWED_FUNCTIONS = frozenset({
    "+", "-", "*", "/", "%", "^", "||", "=", "<>", "!=", "<", "<=", ">", ">=", "~~", "!~~",
    "~~*", "!~~*", "like", "ilike", "and", "or", "not", "is_null", "is_not_null",
    "count", "count_star", "sum", "avg", "mean", "min", "max", "median", "mode", "stddev",
    "stddev_pop", "stddev_samp", "variance", "var_pop", "var_samp", "bool_and", "bool_or",
    "approx_count_distinct", "quantile_cont", "quantile_disc",
    "row_number", "rank", "dense_rank", "percent_rank", "cume_dist", "ntile", "lag", "lead",
    "first_value", "last_value", "nth_value",
    "lower", "upper", "length", "concat", "concat_ws", "trim", "ltrim", "rtrim", "substring",
    "substr", "replace", "round", "floor", "ceil", "ceiling", "abs", "sign", "sqrt", "power",
    "pow", "coalesce", "ifnull", "nullif", "greatest", "least", "date_trunc", "date_part",
    "datepart", "year", "month", "day", "date_diff", "datediff", "age", "make_date",
    "current_date", "startswith", "endswith", "contains", "left", "right", "split_part",
    "regexp_matches", "regexp_replace", "strip_accents",
})
_QUERY_TYPES = frozenset({"SELECT_NODE", "SET_OPERATION_NODE"})
# Positional references (ORDER BY 1, GROUP BY 1) point at select-list items, which are
# checked already. Anywhere else, "#n" would point at a table column, so it is refused.
_POSITIONAL_KEYS = frozenset({"modifiers", "group_expressions", "group_sets"})
_MAX_NODES = 20_000

_PARSER = duckdb.connect(":memory:")


@dataclass
class Decision:
    allowed: bool
    reasons: list[str]
    tables: list[str] | None = None
    sql: str = ""
    rewritten: bool = False


@dataclass(frozen=True)
class _Source:
    """A FROM item. `table` is set for base tables; `cols` for CTEs and derived tables;
    `cols` None means an open VALUES list (literal rows, nothing to leak)."""
    alias: str
    table: str | None = None
    cols: frozenset[str] | None = None


class _Analyzer:
    def __init__(self, allowed: dict[str, set[str]], schema: dict[str, set[str]]) -> None:
        self.allowed = allowed
        self.schema = schema
        self.reasons: list[str] = []
        self.tables: set[str] = set()

    def block(self, reason: str) -> None:
        self.reasons.append(reason)

    def query(self, node: dict, outer: list[list[_Source]], ctes: dict[str, frozenset[str]]) -> list[str]:
        """Check a SELECT or a set operation. Returns its output column names (lower case)."""
        if node.get("type") == "SET_OPERATION_NODE":
            parts = [child for child in node.get("children", []) if isinstance(child, dict)]
            if len(parts) < 2:
                self.block("unsupported set operation")
                return []
            names = self.query(parts[0], outer, ctes)
            for part in parts[1:]:
                self.query(part, outer, ctes)
            self.expr(node.get("modifiers", []), [[], *outer], set(names), ctes, positional_ok=True)
            return names
        if node.get("type") not in _QUERY_TYPES:
            self.block(f"unsupported query node {node.get('type')}")
            return []
        if node.get("sample"):
            self.block("sampling is not allowed")
        local = dict(ctes)
        for entry in node.get("cte_map", {}).get("map", []):
            value = entry["value"]
            if value.get("aliases"):
                self.block("CTE column alias lists are not allowed")
            local[str(entry["key"]).lower()] = frozenset(self.query(value["query_node"], outer, local))
        scope = self.from_scope(node.get("from_table"), outer, local)
        scopes = [scope, *outer]
        aliases = {str(item["alias"]).lower() for item in node.get("select_list", []) if item.get("alias")}
        for key, value in node.items():
            if key in ("from_table", "cte_map", "type"):
                continue
            self.expr(value, scopes, aliases, local, positional_ok=key in _POSITIONAL_KEYS)
        return self.output_names(node, scope)

    def output_names(self, node: dict, scope: list[_Source]) -> list[str]:
        names: list[str] = []
        for item in node.get("select_list", []):
            if _is_star(item):
                for source in scope:
                    names.extend(sorted(_source_cols(source, self.schema)))
            elif item.get("alias"):
                names.append(str(item["alias"]).lower())
            elif item.get("type") == "COLUMN_REF":
                names.append(str(item["column_names"][-1]).lower())
            else:
                names.append("")
        return names

    def from_scope(self, node: Any, outer: list[list[_Source]], ctes: dict) -> list[_Source]:
        if not isinstance(node, dict) or node.get("type") in (None, "EMPTY"):
            return []
        kind = node.get("type")
        if kind == "BASE_TABLE":
            return [self.base_table(node, ctes)]
        if kind == "SUBQUERY":
            if node.get("column_name_alias"):
                self.block("column alias lists are not allowed")
            inner = self.query(node["subquery"]["node"], outer, ctes)
            return [_Source(str(node.get("alias") or "").lower(), None, frozenset(inner))]
        if kind == "JOIN":
            sources = self.from_scope(node.get("left"), outer, ctes) + self.from_scope(node.get("right"), outer, ctes)
            scopes = [sources, *outer]
            if node.get("condition"):
                self.expr(node["condition"], scopes, set(), ctes, positional_ok=False)
            for column in node.get("using_columns", []):
                self.column([column], scopes, set())
            return sources
        if kind == "EXPRESSION_LIST_REF":
            if node.get("column_name_alias"):
                self.block("column alias lists are not allowed")
            self.expr(node.get("expressions", []), [[], *outer], set(), ctes, positional_ok=False)
            return [_Source(str(node.get("alias") or "").lower(), None, None)]
        if kind == "TABLE_FUNCTION":
            self.block(f"table function {_function_name(node)} is not allowed")
            return []
        self.block(f"unsupported FROM node {kind}")
        return []

    def base_table(self, node: dict, ctes: dict) -> _Source:
        name = str(node.get("table_name", "")).lower()
        alias = str(node.get("alias") or name).lower()
        if node.get("catalog_name") or node.get("schema_name") not in ("", None, "main"):
            self.block(f"qualified table name {name} is not allowed")
        if node.get("column_name_alias"):
            self.block("column alias lists are not allowed")
        if node.get("sample"):
            self.block("sampling is not allowed")
        if name in ctes:
            return _Source(alias, None, ctes[name])
        if name not in self.schema:
            self.block(f"unknown table {name}")
            return _Source(alias, None, frozenset())
        if name not in self.allowed:
            self.block(f"table not allowed for role: {name}")
        self.tables.add(name)
        return _Source(alias, name, frozenset(self.schema[name]))

    def expr(self, node: Any, scopes: list[list[_Source]], aliases: set[str], ctes: dict, positional_ok: bool) -> None:
        if isinstance(node, list):
            for child in node:
                self.expr(child, scopes, aliases, ctes, positional_ok)
            return
        if not isinstance(node, dict):
            return
        kind = node.get("type")
        if kind is None:
            if "class" in node:
                self.block(f"unsupported syntax node class {node['class']}")
        elif not isinstance(kind, str) or (kind not in ALLOWED_NODE_TYPES and not kind.startswith(ALLOWED_NODE_PREFIXES)):
            self.block(f"unsupported syntax node {kind if isinstance(kind, str) else 'object'}")
        if node.get("column_name_alias"):
            self.block("column alias lists are not allowed")
        if node.get("sample"):
            self.block("sampling is not allowed")
        if kind == "POSITIONAL_REFERENCE" and not positional_ok:
            self.block("positional reference outside ORDER BY or GROUP BY is not allowed")
        if kind == "COLUMN_REF":
            self.column(node.get("column_names", []), scopes, aliases)
            return
        if kind == "STAR":
            self.star([], scopes)  # a bare STAR node: every source in this FROM clause
        if kind == "FUNCTION":
            self.function(node)
        if kind == "SUBQUERY" and "subquery" in node:
            self.query(node["subquery"]["node"], scopes, ctes)
            return
        for key, value in node.items():
            if isinstance(value, (dict, list)):
                self.expr(value, scopes, aliases, ctes, positional_ok or key in _POSITIONAL_KEYS)

    def function(self, node: dict) -> None:
        name = str(node.get("function_name", "")).lower()
        if node.get("catalog") or node.get("schema"):
            self.block(f"qualified function {name} is not allowed")
        if name not in ALLOWED_FUNCTIONS:
            self.block(f"function {name} is not allowed")

    def column(self, names: list[str], scopes: list[list[_Source]], aliases: set[str]) -> None:
        names = [str(n).lower() for n in names]
        if names and names[-1] == "*":
            self.star(names[:-1], scopes)
        elif len(names) == 1:
            self.bare(names[0], scopes, aliases)
        elif len(names) == 2:
            self.qualified(names[0], names[1], scopes)
        else:
            self.block("nested column reference is not allowed")

    def bare(self, name: str, scopes: list[list[_Source]], aliases: set[str]) -> None:
        for depth, scope in enumerate(scopes):
            holders = [s for s in scope if _has_col(s, name, self.schema)]
            if holders:
                for source in holders:
                    self.check_col(source, name)
                return
            if depth == 0 and name in aliases:
                return  # a select-list alias; its expression was checked where it was written
            whole = [s for s in scope if s.alias == name]
            if whole:
                for source in whole:
                    self.whole_row(source)
                return
        self.block(f"unresolved column {name}")

    def qualified(self, qualifier: str, name: str, scopes: list[list[_Source]]) -> None:
        for scope in scopes:
            for source in scope:
                if source.alias == qualifier:
                    if not _has_col(source, name, self.schema):
                        self.block(f"unresolved column {qualifier}.{name}")
                    else:
                        self.check_col(source, name)
                    return
        self.block(f"unresolved qualifier {qualifier}")

    def star(self, qualifier: list[str], scopes: list[list[_Source]]) -> None:
        sources = scopes[0]
        if qualifier:
            sources = [s for s in sources if s.alias == qualifier[0]]
            if not sources:
                self.block(f"unresolved qualifier {qualifier[0]}")
        for source in sources:
            self.whole_row(source)

    def check_col(self, source: _Source, name: str) -> None:
        if source.table is not None and name not in self.allowed.get(source.table, set()):
            self.block(f"column not allowed for role: {source.table}.{name}")

    def whole_row(self, source: _Source) -> None:
        if source.table is None:
            return  # CTE, derived table or VALUES: its columns were checked where they were produced
        hidden = self.schema.get(source.table, set()) - self.allowed.get(source.table, set())
        if hidden:
            self.block(f"whole-row or star reference to {source.table} exposes restricted columns")


def _has_col(source: _Source, name: str, schema: dict[str, set[str]]) -> bool:
    if source.table is not None:
        return name in schema.get(source.table, set())
    return source.cols is None or name in source.cols


def _source_cols(source: _Source, schema: dict[str, set[str]]) -> set[str]:
    if source.table is not None:
        return set(schema.get(source.table, set()))
    return set(source.cols or set())


def _is_star(item: dict) -> bool:
    if item.get("type") == "STAR":
        return True
    names = item.get("column_names", []) if item.get("type") == "COLUMN_REF" else []
    return bool(names) and names[-1] == "*"


def _function_name(node: dict) -> str:
    return str(node.get("function_name") or node.get("function", {}).get("function_name") or "?")


class Policy:
    """One policy per role. `allowed` maps table -> columns the role may read."""

    def __init__(self, role: str, allowed: dict[str, set[str]], schema: dict[str, set[str]], max_rows: int) -> None:
        self.role = role
        self.allowed = {t.lower(): {c.lower() for c in cols} for t, cols in allowed.items()}
        self.schema = {t.lower(): {c.lower() for c in cols} for t, cols in schema.items()}
        self.max_rows = max_rows

    def check(self, sql: str) -> Decision:
        parsed = self._parse(sql)
        if isinstance(parsed, str):
            return Decision(False, [parsed], sql=sql)
        statements, top = parsed
        if len(statements) != 1:
            return Decision(False, ["exactly one statement is allowed"], sql=sql)
        if top.get("type") not in _QUERY_TYPES:
            return Decision(False, [f"only SELECT is allowed, got {top.get('type')}"], sql=sql)
        if _count_nodes(top) > _MAX_NODES:
            return Decision(False, ["statement is too large"], sql=sql)

        analyzer = _Analyzer(self.allowed, self.schema)
        analyzer.query(top, [], {})
        reasons = list(dict.fromkeys(analyzer.reasons))
        tables = sorted(analyzer.tables)
        if reasons:
            return Decision(False, reasons, tables, sql=sql)
        final_sql, rewritten = self._enforce_limit(sql, top)
        return Decision(True, [], tables, sql=final_sql, rewritten=rewritten)

    def _parse(self, sql: str) -> tuple[list, dict] | str:
        try:
            raw = _PARSER.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0]
        except duckdb.Error as exc:
            return f"parse error: {exc}"
        data = json.loads(raw)
        if data.get("error"):
            if data.get("error_type") == "not implemented":
                return f"not a SELECT statement: {data.get('error_message', '')}"
            return f"parse error: {data.get('error_message', 'unknown')}"
        statements = data.get("statements", [])
        if len(statements) != 1:
            return statements, {}
        return statements, statements[0]["node"]

    def _enforce_limit(self, sql: str, top: dict) -> tuple[str, bool]:
        for modifier in top.get("modifiers", []):
            if modifier.get("type") == "LIMIT_MODIFIER":
                limit = modifier.get("limit") or {}
                literal = limit.get("literal", {}) if isinstance(limit, dict) else {}
                if literal.get("kind") == "INTEGER" and int(literal.get("text", "0")) <= self.max_rows:
                    return sql, False
        body = sql.strip().rstrip(";")
        return f"SELECT * FROM ({body}\n) AS governed_q LIMIT {self.max_rows}", True


def _count_nodes(node: Any) -> int:
    if isinstance(node, dict):
        return 1 + sum(_count_nodes(v) for v in node.values())
    if isinstance(node, list):
        return sum(_count_nodes(v) for v in node)
    return 0
