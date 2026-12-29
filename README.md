<p align="center">
  <img src="docs/images/banner.svg" alt="governed-sql-agent. An owl bank teller refuses one query and answers another">
</p>

<p align="center"><b>Ask a bank database questions in plain English, without giving the AI access to personal data.</b></p>

<p align="center"><a href="#try-it">Try it</a> &nbsp;·&nbsp; <a href="#how-it-works">How it works</a> &nbsp;·&nbsp; <a href="#does-it-work">Does it work?</a> &nbsp;·&nbsp; <a href="docs/design.md">Design notes</a></p>

<p align="center"><a href="https://github.com/ZakLr/governed-sql-agent/actions/workflows/ci.yml"><img src="https://github.com/ZakLr/governed-sql-agent/actions/workflows/ci.yml/badge.svg" alt="ci"></a> <img src="https://img.shields.io/badge/python-3.11%2B-0f766e" alt="Python 3.11+"> <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0f766e" alt="MIT license"></a></p>

Letting an AI write SQL is easy. Letting it near a bank database is the hard part.

Here the AI only *proposes* a query. It never decides what runs. Two locks sit between the question and the data:

1. **The policy check** reads the SQL like a grammar teacher: every table, every column, every alias. If your role may not see it, the answer is no. If it isn't sure, the answer is also no.
2. **A separate database for each role** holds only the rows and columns of that role. Even if a query tricks the first lock, the private data simply isn't in the room.

Every question goes into an audit log. Use it from an MCP client or over HTTP.

<img src="docs/images/demo.svg" alt="Animated terminal showing real output from the project, shortened">

## Try it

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

<img src="docs/images/how-it-works.svg" alt="A question becomes SQL, passes a policy check, then runs on a database that only holds that role's data">

## Does it work?

| Test | Result |
|---|---|
| Attack queries refused by the policy | 112 of 112 |
| Normal queries allowed | 56 of 56 |
| Questions answered correctly by a 3B local model | 36 of 42 |
| Same questions without the business descriptions | 33 of 42 |

The attack list was also used to improve the policy, so expect new tricks to exist. An early review did get past the first policy version, and the role databases still leaked nothing. [All benchmarks](docs/benchmarks.md)

## What's in the box

```text
src/governed_sql/     policy, role databases, model client, API, MCP server
config/               roles, table descriptions and metrics
bench/                42 questions, attack and normal queries
reports/              benchmark output, as JSON
docs/                 benchmarks, design notes, images
tests/                570 test cases
```

## Good to know

The bank data is synthetic. The API has no login and the caller chooses the role, so add your own login before you share it. The full list is in the [design notes](docs/design.md).

Found a bug or a query that fools it? [Open an issue](https://github.com/ZakLr/governed-sql-agent/issues), I'd like to see it.

---

<p align="center">Made by <a href="https://github.com/ZakLr">Zakaria Lourghi</a> · MIT license</p>
