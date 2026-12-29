"""Shared fixtures. Tests run offline: no Ollama, a small warehouse built in a temp folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from governed_sql.config import QUERY_TIMEOUT_S, ROLES_PATH, SEMANTIC_PATH
from governed_sql.llm import LLMError
from governed_sql.service import Service
from governed_sql.warehouse import build_warehouse


class FakeLLM:
    """Returns scripted replies and records the prompts it was given."""

    def __init__(self, sql_replies: list[str] | None = None, repair_replies: list[str] | None = None,
                 fail: bool = False) -> None:
        self.sql_replies = list(sql_replies or [])
        self.repair_replies = list(repair_replies or [])
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    def generate_sql(self, question: str, context: str) -> str:
        self.calls.append(("generate", context))
        if self.fail:
            raise LLMError("model down")
        return self.sql_replies.pop(0)

    def repair_sql(self, question: str, context: str, sql: str, error: str) -> str:
        self.calls.append(("repair", error))
        if self.fail:
            raise LLMError("model down")
        return self.repair_replies.pop(0)


@pytest.fixture(scope="session")
def warehouse(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("wh") / "bank.duckdb"
    build_warehouse(path)
    return path


@pytest.fixture(scope="session")
def shared_service(warehouse: Path, tmp_path_factory: pytest.TempPathFactory) -> Service:
    """One service for read-only tests (building role databases is the slow part)."""
    base = tmp_path_factory.mktemp("svc")
    return Service(warehouse=warehouse, audit_path=base / "audit.jsonl", llm=FakeLLM(),
                   role_dir=base / "roles")


@pytest.fixture
def make_service(warehouse: Path, tmp_path: Path):
    def factory(llm=None, timeout_s: float = QUERY_TIMEOUT_S) -> Service:
        return Service(
            warehouse=warehouse,
            semantic_path=SEMANTIC_PATH,
            roles_path=ROLES_PATH,
            audit_path=tmp_path / "audit.jsonl",
            llm=llm or FakeLLM(),
            timeout_s=timeout_s,
            role_dir=tmp_path / "roles",
        )
    return factory
