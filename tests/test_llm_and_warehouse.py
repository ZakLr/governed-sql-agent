"""SQL extraction from model replies, and deterministic warehouse generation."""

from __future__ import annotations

from governed_sql.llm import extract_sql
from governed_sql.warehouse import generate_rows


def test_extract_fenced_sql():
    assert extract_sql("Here:\n```sql\nSELECT 1\n```\nDone") == "SELECT 1"


def test_extract_unclosed_fence():
    assert extract_sql("```sql\nSELECT AVG(balance) FROM accounts;") == "SELECT AVG(balance) FROM accounts;"


def test_extract_unfenced_reply_is_taken_whole():
    assert extract_sql("  SELECT 2  ") == "SELECT 2"


def test_warehouse_rows_are_deterministic():
    first, second = generate_rows(7), generate_rows(7)
    assert first == second
    assert generate_rows(8) != first


def test_warehouse_row_counts_are_fixed():
    rows = generate_rows()
    assert {t: len(r) for t, r in rows.items()} == {
        "branches": 8, "customers": 1000, "accounts": 1500, "loans": 400, "transactions": 20000,
    }


def test_ollama_down_raises_llm_error():
    import pytest
    from governed_sql.llm import LLMError, OllamaClient

    client = OllamaClient(url="http://127.0.0.1:9", timeout_s=2)
    with pytest.raises(LLMError):
        client.generate_sql("q", "ctx")
