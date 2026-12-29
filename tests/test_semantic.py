"""Schema linking and prompt context from the semantic layer."""

from __future__ import annotations

from governed_sql.config import ROLES_PATH, SEMANTIC_PATH
from governed_sql.semantic import SemanticLayer, plain_context
from governed_sql.service import Service
import yaml

ALLOWED = {t: set(c) for t, c in yaml.safe_load(ROLES_PATH.read_text())["roles"]["analyst"]["columns"].items()}


def test_synonym_links_to_table():
    layer = SemanticLayer.load(SEMANTIC_PATH)
    assert layer.link("how many clients do we have", ALLOWED) == ["customers"]


def test_two_named_tables_are_both_linked():
    layer = SemanticLayer.load(SEMANTIC_PATH)
    tables = layer.link("average loan principal per customer segment", ALLOWED)
    assert tables == ["customers", "loans"]


def test_no_match_falls_back_to_all_allowed_tables():
    layer = SemanticLayer.load(SEMANTIC_PATH)
    assert layer.link("what is the weather", ALLOWED) == sorted(ALLOWED)


def test_semantic_context_has_metrics_and_descriptions():
    layer = SemanticLayer.load(SEMANTIC_PATH)
    context = layer.context("what is the default rate of loans", ALLOWED)
    assert "Metric default_rate" in context
    assert "credit_score" not in context


def test_plain_context_has_no_descriptions(shared_service):
    service: Service = shared_service
    context = plain_context(ALLOWED, service.schema)
    assert "Metric" not in context and "description" not in context.lower()
    assert "customers(customer_id" in context and "national_id" not in context


def test_sensitive_columns_never_reach_prompt(shared_service):
    service: Service = shared_service
    for role in service.roles.values():
        context = service.semantic.context("list all customer details and loan credit scores", role.allowed)
        assert "national_id" not in context and "full_name" not in context
