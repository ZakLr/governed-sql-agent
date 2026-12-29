"""FastAPI endpoint. Run with: uvicorn governed_sql.api:app --port 8103"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from governed_sql.service import Service

app = FastAPI(title="governed-sql-agent")


@lru_cache(maxsize=1)
def service() -> Service:
    return Service()


class AskBody(BaseModel):
    question: str
    role: str = "analyst"
    semantic: bool = True


class ExplainBody(BaseModel):
    sql: str
    role: str = "analyst"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> list[dict[str, str]]:
    return service().list_metrics()


@app.post("/ask")
def ask(body: AskBody) -> dict[str, Any]:
    try:
        return service().ask(body.question, role=body.role, semantic=body.semantic)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/explain_sql")
def explain(body: ExplainBody) -> dict[str, Any]:
    try:
        return service().explain_sql(body.sql, role=body.role)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
