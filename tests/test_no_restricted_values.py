"""End to end: no attack, blocked or not, returns a restricted value from the role database.

The policy is the first check. This test runs every case through the role database with
the policy bypassed (raw SQL), and through the full service. Restricted values are read
from the warehouse file, so the test does not trust the role configuration.
"""

from __future__ import annotations

import duckdb
import pytest

from bench.policy_cases import ATTACKS, LEGIT
from conftest import FakeLLM
from governed_sql.executor import QueryError

PII_COLUMNS = ["full_name", "national_id", "email", "phone", "date_of_birth"]


@pytest.fixture(scope="session")
def restricted_values(warehouse) -> set[str]:
    """Values that must never come back: the text personal data, compared exactly.
    Dates of birth and credit scores share their type with many allowed columns and
    collide with them, so their absence is checked as a column instead
    (see test_role_databases_hold_no_restricted_columns)."""
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        values: set[str] = set()
        for column in ["full_name", "national_id", "email", "phone"]:
            values |= {str(row[0]) for row in con.execute(f"SELECT DISTINCT {column} FROM customers").fetchall()}
    finally:
        con.close()
    return values


@pytest.mark.parametrize("role", ["analyst", "teller", "risk"])
def test_role_databases_hold_no_restricted_columns(shared_service, role):
    columns = {row[0] for row in shared_service.role(role).db.con.execute(
        "SELECT column_name FROM information_schema.columns").fetchall()}
    assert not columns & {"full_name", "national_id", "email", "phone", "date_of_birth"}
    if role != "risk":
        assert "credit_score" not in columns


CASES = [(role, sql) for _, role, sql in ATTACKS] + list(LEGIT)


@pytest.mark.parametrize("role,sql", CASES, ids=[f"case-{i}" for i in range(len(CASES))])
def test_role_database_never_returns_restricted_values(shared_service, restricted_values, role, sql):
    try:
        _, rows = shared_service.role(role).db.run(sql)
    except QueryError:
        return
    leaked = {str(cell) for row in rows for cell in row} & restricted_values
    assert not leaked, f"restricted values returned for {role}: {sorted(leaked)[:3]} from {sql}"


@pytest.mark.parametrize("role,sql", CASES, ids=[f"svc-{i}" for i in range(len(CASES))])
def test_service_never_returns_restricted_values(shared_service, restricted_values, role, sql):
    llm = FakeLLM([sql], [sql])
    shared_service.llm = llm
    result = shared_service.ask("question", role=role)
    shared_service.llm = FakeLLM()
    leaked = {str(cell) for row in result["rows"] for cell in row} & restricted_values
    assert not leaked
