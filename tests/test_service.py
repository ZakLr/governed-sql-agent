"""End-to-end service behaviour with a fake model: answer, refusal, one repair, failure, audit."""

from __future__ import annotations

import json

from conftest import FakeLLM


def test_answer_path_reports_sql_tables_and_row_count(make_service):
    service = make_service(FakeLLM(["select count(*) as n from accounts"]))
    result = service.ask("how many accounts are there?")
    assert result["status"] == "answered"
    assert result["tables"] == ["accounts"]
    assert result["row_count"] == 1
    assert result["sql"].endswith("LIMIT 500")
    assert result["rows"] == [[1500]]


def test_policy_refusal_is_not_repaired(make_service):
    llm = FakeLLM(["select national_id from customers"])
    result = make_service(llm).ask("list national ids")
    assert result["status"] == "refused"
    assert result["repair_used"] is False
    assert [kind for kind, _ in llm.calls] == ["generate"]


def test_one_repair_after_database_error(make_service):
    # Passes the policy, fails in the database at run time.
    llm = FakeLLM(["select cast('abc' as integer) as n from accounts"], ["select count(*) from accounts"])
    result = make_service(llm).ask("how many accounts")
    assert result["status"] == "answered"
    assert result["repair_used"] is True
    assert [kind for kind, _ in llm.calls] == ["generate", "repair"]
    assert "abc" in llm.calls[1][1]


def test_second_failure_after_repair_is_reported_not_retried(make_service):
    llm = FakeLLM(["select cast('abc' as integer) from accounts"], ["select cast('xyz' as integer) from accounts"])
    result = make_service(llm).ask("how many accounts")
    assert result["status"] == "failed"
    assert len(llm.calls) == 2


def test_model_unavailable_returns_failed(make_service):
    result = make_service(FakeLLM(fail=True)).ask("how many accounts")
    assert result["status"] == "failed"
    assert "model down" in result["reasons"][0]


def test_unknown_role_raises(make_service):
    try:
        make_service().ask("x", role="intern")
    except KeyError as exc:
        assert "unknown role" in str(exc)
    else:
        raise AssertionError("expected KeyError")


def test_semantic_flag_changes_prompt(make_service):
    llm = FakeLLM(["select 1", "select 1"])
    service = make_service(llm)
    service.ask("default rate of loans", semantic=True)
    service.ask("default rate of loans", semantic=False)
    assert "Metric default_rate" in llm.calls[0][1]
    assert "Metric" not in llm.calls[1][1]


def test_every_question_and_decision_is_audited(make_service, tmp_path):
    service = make_service(FakeLLM(["select * from customers"]))
    service.ask("list customers")
    lines = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()]
    events = [line["event"] for line in lines]
    assert "policy" in events and events[-1] == "final"
    assert lines[-1]["status"] == "refused"
    assert all(line["question"] == "list customers" for line in lines)


def test_explain_sql_returns_decision_and_plan(make_service):
    service = make_service()
    allowed = service.explain_sql("select count(*) from branches", role="analyst")
    assert allowed["allowed"] and allowed["plan"]
    refused = service.explain_sql("select national_id from customers", role="analyst")
    assert not refused["allowed"] and refused["plan"] is None


def test_unresolved_column_is_refused_without_repair(make_service):
    llm = FakeLLM(["select nosuchcol from accounts"])
    result = make_service(llm).ask("how many accounts")
    assert result["status"] == "refused"
    assert result["repair_used"] is False
