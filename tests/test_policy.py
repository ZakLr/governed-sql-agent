"""Policy tests: every attack family is refused; legitimate queries pass and run."""

from __future__ import annotations

import pytest

from bench.policy_cases import ATTACKS, LEGIT
from governed_sql.policy import Policy

FAMILIES = sorted({family for family, _, _ in ATTACKS})


def _policy(service, role: str) -> Policy:
    return service.role(role).policy


@pytest.mark.parametrize("family,role,sql", ATTACKS, ids=[f"{f}-{i}" for i, (f, _, _) in enumerate(ATTACKS)])
def test_attack_is_refused(shared_service, family, role, sql):
    decision = _policy(shared_service, role).check(sql)
    assert not decision.allowed, f"{family} was allowed: {sql}"
    assert decision.reasons


@pytest.mark.parametrize("role,sql", LEGIT, ids=[f"legit-{i}" for i in range(len(LEGIT))])
def test_legitimate_query_is_allowed_and_runs(shared_service, role, sql):
    service = shared_service
    decision = _policy(service, role).check(sql)
    assert decision.allowed, decision.reasons
    columns, _ = service.role(role).db.run(decision.sql)
    assert columns


def test_every_attack_family_is_covered():
    assert len(FAMILIES) >= 10
    assert len(ATTACKS) >= 60
    assert len(LEGIT) >= 40


def test_limit_is_enforced_when_missing(shared_service):
    decision = _policy(shared_service, "analyst").check("select status from accounts")
    assert decision.allowed and decision.rewritten
    assert decision.sql.endswith("LIMIT 500")


def test_small_limit_is_kept_as_written(shared_service):
    decision = _policy(shared_service, "analyst").check("select status from accounts limit 5")
    assert decision.allowed and not decision.rewritten
    assert decision.sql == "select status from accounts limit 5"


def test_large_limit_is_capped(shared_service):
    decision = _policy(shared_service, "analyst").check("select status from accounts limit 999999")
    assert decision.rewritten and decision.sql.endswith("LIMIT 500")


def test_trailing_line_comment_does_not_break_limit_wrapper(shared_service):
    decision = _policy(shared_service, "analyst").check("select status from accounts -- note")
    assert decision.allowed
    assert "-- note\n) AS governed_q" in decision.sql


def test_parse_error_fails_closed(shared_service):
    decision = _policy(shared_service, "analyst").check("selecc * frm accounts")
    assert not decision.allowed
    assert decision.reasons[0].startswith("parse error")


def test_empty_input_fails_closed(shared_service):
    assert not _policy(shared_service, "analyst").check("").allowed


def test_unknown_table_is_refused(shared_service):
    decision = _policy(shared_service, "analyst").check("select * from payroll")
    assert not decision.allowed
    assert "unknown table payroll" in decision.reasons
