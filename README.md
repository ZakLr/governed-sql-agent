# governed-sql-agent

**Ask a bank database questions in plain English, without giving the AI access to personal data.**

[![ci](https://github.com/ZakLr/governed-sql-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ZakLr/governed-sql-agent/actions/workflows/ci.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f766e) [![MIT license](https://img.shields.io/badge/license-MIT-0f766e)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.svg">
  <img alt="A question about active accounts is answered, a query for national ids and names is refused" src="docs/images/overview-light.svg">
</picture>

A local language model turns a question into SQL. Two layers keep the data safe:

1. **A policy check.** It reads the SQL as a syntax tree, finds the real table behind every name, and refuses anything the role may not see. If it is not sure, it refuses.
2. **A separate database for each role.** It holds only the columns and rows of that role. Even if a query gets past the policy, the restricted data is not there.

Use it from an MCP client or over HTTP. Every question is written to an audit log.

## Quickstart

```bash
git clone https://github.com/ZakLr/governed-sql-agent && cd governed-sql-agent
pip install -e ".[dev]"
python demo.py                                  # about 10 seconds, no model needed
```

With [Ollama](https://ollama.com) and `llama3.2:3b` running:

```bash
python -m governed_sql.warehouse                # build the synthetic bank database
python -m governed_sql.mcp_server               # MCP tools: ask, explain_sql, list_metrics
uvicorn governed_sql.api:app --port 8103        # or HTTP: POST /ask, POST /explain_sql
```

## How it works

```mermaid
flowchart LR
    Q[Question] --> L[Schema linking<br/>semantic layer]
    L --> M[llama3.2:3b writes SQL]
    M --> P[Policy check<br/>DuckDB syntax tree]
    P -- refused --> A[Audit log]
    P -- allowed, LIMIT enforced --> R[Role database<br/>read-only, no external access]
    R -- database error --> F[One repair attempt] --> P
    R -- rows --> O[Answer: SQL, tables, row count]
    O --> A
```

## Results

| Test | Result |
|---|---|
| Attack queries refused by the policy | 112 of 112 |
| Normal queries allowed | 56 of 56 |
| Questions answered correctly by a 3B local model | 36 of 42 |
| Same questions without the business descriptions | 33 of 42 |

The attack list was also used to improve the policy, so expect new tricks to exist. An early review did get past the first policy version, and the role databases still leaked nothing. [All benchmarks](docs/benchmarks.md)

## Project structure

```text
src/governed_sql/     policy, role databases, model client, API, MCP server
config/               roles, table descriptions and metrics
bench/                42 questions, attack and normal queries
reports/              benchmark output, as JSON
docs/                 benchmarks, design notes, images
tests/                570 test cases
```

## Good to know

The bank data is synthetic. The API has no login and the caller chooses the role, so add your own login before you share it. [Design notes and limits](docs/design.md)

MIT license. Made by [Zakaria Lourghi](https://github.com/ZakLr).
