"""Semantic layer: business names, joins and metrics, used for schema linking and prompts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class SemanticLayer:
    tables: dict
    joins: list[tuple[str, str]]
    metrics: list[dict]

    @classmethod
    def load(cls, path: Path) -> "SemanticLayer":
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        joins = [tuple(j) for j in data["joins"]]
        return cls(tables=data["tables"], joins=joins, metrics=data["metrics"])

    def link(self, question: str, allowed: dict[str, set[str]]) -> list[str]:
        """Tables named in the question (by table, column or synonym), plus joined neighbours."""
        text = question.lower()
        by_table = {t for t in allowed if _mentions(text, [t, *self.tables[t].get("synonyms", [])])}
        by_column = {
            t for t in allowed
            for column, cmeta in self.tables[t]["columns"].items()
            if column in allowed[t] and _mentions(text, [column.replace("_", " "), *cmeta.get("synonyms", [])])
        }
        # Table names win; column names are used only when no table is named.
        hits = by_table or by_column
        return sorted(hits) if hits else sorted(allowed)

    def context(self, question: str, allowed: dict[str, set[str]]) -> str:
        """Prompt context: linked tables with descriptions, joins and matching metrics."""
        tables = self.link(question, allowed)
        lines = []
        for table in tables:
            meta = self.tables[table]
            lines.append(f"Table {table}: {meta['description']}")
            for column in meta["columns"]:
                if column in allowed[table]:
                    desc = meta["columns"][column]["description"]
                    lines.append(f"  {column}: {desc}")
        joins = [f"{a} = {b}" for a, b in self.joins if a.split(".")[0] in tables and b.split(".")[0] in tables]
        if joins:
            lines.append("Joins: " + "; ".join(joins))
        for metric in self.metrics:
            used = _tables_in(metric["sql"], list(self.tables))
            if used and set(used) <= set(tables):
                lines.append(f"Metric {metric['name']}: {metric['description']} = {metric['sql']}")
        return "\n".join(lines)


def plain_context(allowed: dict[str, set[str]], schema: dict[str, list[str]]) -> str:
    """Baseline prompt context: raw table and column names only, no meaning, joins or metrics."""
    return "\n".join(f"{t}({', '.join(c for c in schema[t] if c in allowed[t])})" for t in sorted(allowed))


def _mentions(text: str, terms: list[str]) -> bool:
    for term in terms:
        pattern = rf"\b{re.escape(term.lower())}s?\b"
        if re.search(pattern, text):
            return True
    return False


def _tables_in(sql: str, known: list[str]) -> list[str]:
    """Known table names a metric SQL refers to (written as table.column)."""
    return [t for t in re.findall(r"\b([a-z_]+)\.[a-z_*]", sql.lower()) if t in known]
