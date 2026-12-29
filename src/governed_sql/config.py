"""Paths and runtime settings. Everything is local; the only network call is to Ollama."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "bank.duckdb"
SEMANTIC_PATH = ROOT / "config" / "semantic_layer.yaml"
ROLES_PATH = ROOT / "config" / "roles.yaml"
AUDIT_PATH = ROOT / "data" / "audit.jsonl"

PORT = 8103
OLLAMA_URL = "http://localhost:11434"
MODEL = "llama3.2:3b"
MAX_ROWS = 500
QUERY_TIMEOUT_S = 10.0
