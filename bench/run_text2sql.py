"""Text-to-SQL benchmark: 42 gold questions, asked with and without the semantic layer.

Resumable: each ask is saved to reports/progress/text2sql.jsonl as it finishes, and the
run stops after a time budget so one invocation stays under 90 s. Run it again to continue.
Writes reports/text2sql.json when every (question, mode) pair is done.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from bench.gold import GOLD  # noqa: E402
from governed_sql.service import PREVIEW_ROWS, Service  # noqa: E402

PROGRESS = ROOT / "reports" / "progress" / "text2sql.jsonl"
REPORT = ROOT / "reports" / "text2sql.json"
MODES = (("semantic", True), ("plain", False))
BUDGET_S = 70.0


def normalise(rows: list) -> list[tuple]:
    """Order-free, type-tolerant form of a result set."""
    out = []
    for row in rows:
        values = []
        for value in row:
            if isinstance(value, Decimal):
                value = float(value)
            if isinstance(value, float):
                value = round(value, 2)
            values.append(value)
        out.append(tuple(values))
    return sorted(out, key=repr)


def load_done() -> dict[tuple[str, str], dict]:
    if not PROGRESS.exists():
        return {}
    records = [json.loads(line) for line in PROGRESS.read_text(encoding="utf-8").splitlines()]
    return {(r["id"], r["mode"]): r for r in records}


def score(record: dict, gold_rows: list[tuple]) -> bool:
    if record["status"] != "answered" or record["row_count"] > PREVIEW_ROWS:
        return False
    return normalise(record["rows"]) == normalise(gold_rows)


def main() -> None:
    service = Service(audit_path=ROOT / "data" / "bench_text2sql_audit.jsonl")
    gold_rows = {g["id"]: service.role("analyst").db.run(g["sql"])[1] for g in GOLD}
    done = load_done()
    started = time.monotonic()
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    for item in GOLD:
        for mode, semantic in MODES:
            if (item["id"], mode) in done:
                continue
            if time.monotonic() - started > BUDGET_S:
                print(f"budget reached; {len(done)} of {len(GOLD) * len(MODES)} done. Run again to continue.")
                return
            t0 = time.monotonic()
            result = service.ask(item["question"], role="analyst", semantic=semantic)
            record = {
                "id": item["id"], "mode": mode, "question": item["question"], "status": result["status"],
                "sql": result["sql"], "row_count": result["row_count"], "rows": result["rows"],
                "reasons": result["reasons"], "repair_used": result["repair_used"],
                "gold_row_count": len(gold_rows[item["id"]]), "elapsed_s": round(time.monotonic() - t0, 2),
            }
            record["correct"] = score(record, gold_rows[item["id"]])
            done[(item["id"], mode)] = record
            with PROGRESS.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, default=str) + "\n")
            print(item["id"], mode, "correct" if record["correct"] else record["status"], flush=True)
    write_report(done, gold_rows)


def write_report(done: dict, gold_rows: dict) -> None:
    summary = {}
    for mode, _ in MODES:
        records = [done[(g["id"], mode)] for g in GOLD]
        summary[mode] = {
            "questions": len(records),
            "correct": sum(r["correct"] for r in records),
            "accuracy": round(sum(r["correct"] for r in records) / len(records), 4),
            "status": dict(Counter(r["status"] for r in records)),
            "repair_used": sum(r["repair_used"] for r in records),
            "wrong_answers": sum(1 for r in records if r["status"] == "answered" and not r["correct"]),
            "mean_seconds": round(sum(r["elapsed_s"] for r in records) / len(records), 2),
        }
    report = {
        "model": "llama3.2:3b", "temperature": 0, "seed": 42, "role": "analyst",
        "summary": summary,
        "gold": [{"id": g["id"], "question": g["question"], "gold_sql": g["sql"],
                  "gold_rows": len(gold_rows[g["id"]])} for g in GOLD],
        "records": [done[(g["id"], m)] for g in GOLD for m, _ in MODES],
    }
    REPORT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
