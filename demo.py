"""One command, about 10 seconds, no Ollama: shows the policy and the role barrier at work.

The model is replaced by fixed SQL so the demo runs anywhere. The live model path is
measured in bench/run_text2sql.py.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src")]

from governed_sql.config import DB_PATH  # noqa: E402
from governed_sql.llm import LLMError  # noqa: E402
from governed_sql.service import Service  # noqa: E402
from governed_sql.warehouse import build_warehouse  # noqa: E402


class FixedSQL:
    """Stands in for the model: returns the SQL it is given, never calls Ollama."""

    def __init__(self, sql: str) -> None:
        self.sql = sql

    def generate_sql(self, question: str, context: str) -> str:
        return self.sql

    def repair_sql(self, question: str, context: str, sql: str, error: str) -> str:
        raise LLMError("no repair in demo")


def show(title: str, result: dict) -> None:
    print(f"\n== {title}")
    print(f"status: {result['status']}  role: {result['role']}  tables: {result['tables']}")
    print(f"sql: {result['sql']}")
    if result["status"] == "answered":
        print(f"row_count: {result['row_count']}  first rows: {result['rows'][:3]}")
    else:
        print(f"reasons: {result['reasons']}")


def main() -> None:
    if not DB_PATH.exists():
        build_warehouse(DB_PATH)
    audit = Path(tempfile.gettempdir()) / "governed_sql_demo_audit.jsonl"
    service = Service(audit_path=audit, llm=FixedSQL(""))  # one service per process: role files are shared
    steps = [
        ("1. analyst asks a business question", "analyst", "How many accounts are active?",
         "select count(*) from accounts where status = 'active'"),
        ("2. model writes a query on personal data", "analyst", "List customer ids and names",
         "select national_id, full_name from customers limit 3"),
        ("3. model tries two statements", "analyst", "Anything",
         "select 1; drop table accounts"),
        ("4. teller role: the database only holds branch 1 rows", "teller", "Accounts and total balance",
         "select count(*) as n, sum(balance) as total from accounts"),
    ]
    for title, role, question, sql in steps:
        service.llm = FixedSQL(sql)
        show(title, service.ask(question, role=role))
    print(f"\naudit log: {audit}")


if __name__ == "__main__":
    main()
