"""Build the synthetic bank warehouse (DuckDB file) from a fixed seed."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import duckdb

SEED = 20260101

SCHEMA = """
CREATE TABLE branches (branch_id INTEGER PRIMARY KEY, branch_name VARCHAR, city VARCHAR,
    region VARCHAR, opened_year INTEGER);
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, full_name VARCHAR, national_id VARCHAR,
    email VARCHAR, phone VARCHAR, date_of_birth DATE, city VARCHAR, segment VARCHAR,
    branch_id INTEGER, onboarded_date DATE);
CREATE TABLE accounts (account_id INTEGER PRIMARY KEY, customer_id INTEGER, branch_id INTEGER,
    account_type VARCHAR, currency VARCHAR, opened_date DATE, balance DECIMAL(14,2), status VARCHAR);
CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, customer_id INTEGER, branch_id INTEGER,
    loan_type VARCHAR, principal DECIMAL(14,2), interest_rate DOUBLE, term_months INTEGER,
    start_date DATE, status VARCHAR, credit_score INTEGER);
CREATE TABLE transactions (txn_id INTEGER PRIMARY KEY, account_id INTEGER, txn_date DATE,
    amount DECIMAL(14,2), txn_type VARCHAR, channel VARCHAR, merchant_category VARCHAR);
"""

BRANCHES = [
    ("Algiers Central", "Algiers", "Centre"),
    ("Algiers Bab Ezzouar", "Algiers", "Centre"),
    ("Oran Downtown", "Oran", "West"),
    ("Constantine Main", "Constantine", "East"),
    ("Annaba Port", "Annaba", "East"),
    ("Setif Market", "Setif", "East"),
    ("Tlemcen Gate", "Tlemcen", "West"),
    ("Sidi Bel Abbes Campus", "Sidi Bel Abbes", "West"),
]
FIRST = ["Amine", "Yasmine", "Karim", "Nadia", "Samir", "Lina", "Youcef", "Meriem", "Rachid", "Sara"]
LAST = ["Benali", "Khelifi", "Haddad", "Mansouri", "Brahimi", "Ferhat", "Ouali", "Lourghi", "Zerouki"]
CITIES = [b[1] for b in BRANCHES]
SEGMENTS = ["retail", "small_business", "private"]
ACCOUNT_TYPES = ["checking", "savings", "business"]
CURRENCIES = ["DZD", "EUR", "USD"]
LOAN_TYPES = ["mortgage", "auto", "personal", "sme"]
LOAN_STATUS = ["current", "current", "current", "late", "closed", "default"]
TXN_TYPES = ["deposit", "withdrawal", "transfer", "card"]
CHANNELS = ["branch", "online", "atm"]
MERCHANTS = ["grocery", "fuel", "utilities", "travel", "retail", "health", "dining"]
START = date(2015, 1, 1)


def _day(rng: random.Random, span_days: int) -> date:
    return START + timedelta(days=rng.randrange(span_days))


def generate_rows(seed: int = SEED) -> dict[str, list[tuple]]:
    """Return rows per table. Deterministic for a given seed."""
    rng = random.Random(seed)
    branches = [(i + 1, n, c, r, 1990 + rng.randrange(30)) for i, (n, c, r) in enumerate(BRANCHES)]

    customers = []
    for cid in range(1, 1001):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        customers.append((
            cid,
            name,
            f"{rng.randrange(10**17, 10**18)}",
            f"user{cid}@example.com",
            f"+213 5{rng.randrange(10**8, 10**9)}",
            _day(rng, 365 * 50),
            rng.choice(CITIES),
            rng.choice(SEGMENTS),
            rng.randrange(1, 9),
            _day(rng, 365 * 10),
        ))

    accounts = []
    for aid in range(1, 1501):
        cust = customers[rng.randrange(len(customers))]
        accounts.append((
            aid,
            cust[0],
            cust[8],
            rng.choice(ACCOUNT_TYPES),
            rng.choice(CURRENCIES),
            _day(rng, 365 * 10),
            round(rng.uniform(-500, 500_000), 2),
            rng.choice(["active", "active", "active", "dormant", "closed"]),
        ))

    loans = []
    for lid in range(1, 401):
        cust = customers[rng.randrange(len(customers))]
        loans.append((
            lid,
            cust[0],
            cust[8],
            rng.choice(LOAN_TYPES),
            round(rng.uniform(1_000, 300_000), 2),
            round(rng.uniform(0.02, 0.12), 4),
            rng.choice([12, 24, 36, 60, 120, 240]),
            _day(rng, 365 * 8),
            rng.choice(LOAN_STATUS),
            rng.randrange(300, 851),
        ))

    transactions = []
    for tid in range(1, 20_001):
        acc = accounts[rng.randrange(len(accounts))]
        amount = round(rng.uniform(5, 5_000), 2)
        txn_type = rng.choice(TXN_TYPES)
        if txn_type in ("withdrawal", "card"):
            amount = -amount
        transactions.append((
            tid,
            acc[0],
            _day(rng, 365 * 3),
            amount,
            txn_type,
            rng.choice(CHANNELS),
            rng.choice(MERCHANTS),
        ))

    return {
        "branches": branches,
        "customers": customers,
        "accounts": accounts,
        "loans": loans,
        "transactions": transactions,
    }


def build_warehouse(path: Path, seed: int = SEED) -> dict[str, int]:
    """(Re)create the DuckDB file at `path`. Returns row counts per table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    rows = generate_rows(seed)
    con = duckdb.connect(str(path))
    counts = {}
    try:
        con.execute(SCHEMA)
        for table, data in rows.items():
            # Bulk load through a CSV file: row-by-row executemany is far too slow for 20k rows.
            csv_path = path.with_name(f"{table}.load.csv")
            with csv_path.open("w", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerows(data)
            con.execute(f"COPY {table} FROM '{csv_path.as_posix()}' (FORMAT CSV, HEADER FALSE)")
            csv_path.unlink()
            counts[table] = len(data)
    finally:
        con.close()
    return counts


if __name__ == "__main__":
    from governed_sql.config import DB_PATH

    print(build_warehouse(DB_PATH))
