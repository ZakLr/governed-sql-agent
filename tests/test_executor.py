"""Second barrier: the role database cannot read files, reach the network, write, or run forever."""

from __future__ import annotations

import pytest

from governed_sql.executor import QueryError


def test_role_database_has_only_allowed_columns(shared_service):
    db = shared_service.role("analyst").db
    columns, _ = db.run("select * from customers limit 1")
    assert "national_id" not in columns and "email" not in columns


def test_teller_sees_branch_one_rows_only(shared_service):
    db = shared_service.role("teller").db
    _, rows = db.run("select distinct branch_id from accounts")
    assert rows == [(1,)]


def test_teller_transactions_are_limited_to_branch_one_accounts(shared_service):
    db = shared_service.role("teller").db
    _, rows = db.run("select count(*) from transactions t where t.account_id not in (select account_id from accounts)")
    assert rows == [(0,)]


def test_external_file_read_fails_in_database(shared_service):
    db = shared_service.role("analyst").db
    with pytest.raises(QueryError):
        db.run("select * from read_csv('x.csv')")


def test_write_fails_in_database(shared_service):
    db = shared_service.role("analyst").db
    with pytest.raises(QueryError):
        db.run("create table t as select 1")


def test_external_access_cannot_be_reenabled(shared_service):
    db = shared_service.role("analyst").db
    with pytest.raises(QueryError):
        db.run("SET enable_external_access = true")


def test_query_timeout_interrupts_long_query(make_service):
    service = make_service(timeout_s=0.3)
    db = service.role("analyst").db
    with pytest.raises(QueryError, match="timed out"):
        db.run("select count(*) from transactions a, transactions b, transactions c")



def test_role_database_runs_with_memory_and_thread_limits(shared_service):
    db = shared_service.role("analyst").db
    _, rows = db.run("select current_setting('memory_limit'), current_setting('threads')")
    assert rows[0][1] == 1 and rows[0][0] != ""


def test_long_cells_are_capped_before_they_leave_the_database(make_service):
    db = make_service().role("analyst").db
    _, rows = db.run("select repeat('a', 5000) as s")
    assert len(rows[0][0]) <= 203

