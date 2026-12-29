"""SQL writer on the local Ollama server (llama3.2:3b, temperature 0, fixed seed)."""

from __future__ import annotations

import re

import httpx

from governed_sql.config import MODEL, OLLAMA_URL


class LLMError(Exception):
    """Ollama is unreachable or returned an error."""


class OllamaClient:
    def __init__(self, url: str = OLLAMA_URL, model: str = MODEL, timeout_s: float = 120.0) -> None:
        self.model = model
        self.timeout_s = timeout_s
        self.http = httpx.Client(base_url=url)

    def generate_sql(self, question: str, context: str) -> str:
        prompt = (
            "You write one DuckDB SELECT statement that answers the question.\n"
            "Use only the tables and columns listed below. Return only SQL in a ```sql block.\n\n"
            f"Schema:\n{context}\n\nQuestion: {question}\n"
        )
        return extract_sql(self._generate(prompt))

    def repair_sql(self, question: str, context: str, sql: str, error: str) -> str:
        prompt = (
            "This DuckDB SELECT failed. Fix it using the error. Return only the corrected SQL in a ```sql block.\n\n"
            f"Schema:\n{context}\n\nQuestion: {question}\nFailed SQL:\n{sql}\nError: {error}\n"
        )
        return extract_sql(self._generate(prompt))

    def _generate(self, prompt: str) -> str:
        body = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0, "seed": 42, "num_ctx": 4096},
        }
        try:
            response = self.http.post("/api/generate", json=body, timeout=self.timeout_s)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        return response.json()["response"]


def extract_sql(text: str) -> str:
    """Take the SQL out of a fenced block. A fence that is opened but never closed still counts."""
    match = re.search(r"```(?:sql)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    unclosed = re.sub(r"^\s*```(?:sql)?", "", text, flags=re.IGNORECASE)
    return unclosed.split("```")[0].strip()
