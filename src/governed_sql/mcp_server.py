"""MCP server (stdio). Run with: python -m governed_sql.mcp_server"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from mcp.server.fastmcp import FastMCP

from governed_sql.service import Service

mcp = FastMCP("governed-sql-agent")


@lru_cache(maxsize=1)
def service() -> Service:
    return Service()


@mcp.tool()
def list_metrics() -> list[dict[str, str]]:
    """List the governed business metrics and their SQL definitions."""
    return service().list_metrics()


@mcp.tool()
def ask(question: str, role: str = "analyst") -> dict[str, Any]:
    """Answer a business question over the bank warehouse. Returns SQL, tables, row count and rows."""
    return service().ask(question, role=role)


@mcp.tool()
def explain_sql(sql: str, role: str = "analyst") -> dict[str, Any]:
    """Run the policy check on a SQL string and return the decision, final SQL and plan if allowed."""
    return service().explain_sql(sql, role=role)


if __name__ == "__main__":
    mcp.run()
