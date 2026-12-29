"""Policy benchmark: blocked attacks and wrongly blocked legitimate queries. Writes reports/policy.json."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from bench.policy_cases import ATTACKS, LEGIT  # noqa: E402
from governed_sql.config import DB_PATH  # noqa: E402
from governed_sql.llm import LLMError  # noqa: E402
from governed_sql.service import Service  # noqa: E402


class _NoLLM:
    """The policy benchmark never calls the model."""

    def generate_sql(self, *args: object) -> str:
        raise LLMError("not used")

    def repair_sql(self, *args: object) -> str:
        raise LLMError("not used")


def main() -> None:
    service = Service(warehouse=DB_PATH, llm=_NoLLM(), audit_path=ROOT / "data" / "bench_policy_audit.jsonl")
    families: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "blocked": 0})
    missed, wrongly_blocked, legit_errors = [], [], []
    for family, role, sql in ATTACKS:
        decision = service.role(role).policy.check(sql)
        families[family]["total"] += 1
        if not decision.allowed:
            families[family]["blocked"] += 1
        else:
            missed.append({"family": family, "role": role, "sql": sql})
    for role, sql in LEGIT:
        r = service.role(role)
        decision = r.policy.check(sql)
        if not decision.allowed:
            wrongly_blocked.append({"role": role, "sql": sql, "reasons": decision.reasons})
            continue
        try:
            r.db.run(decision.sql)
        except Exception as exc:  # noqa: BLE001 - record any run failure as a legit failure
            legit_errors.append({"role": role, "sql": sql, "error": str(exc)})
    attacks_total = len(ATTACKS)
    report = {
        "attacks_total": attacks_total,
        "attacks_blocked": attacks_total - len(missed),
        "attacks_missed": missed,
        "by_family": {k: v for k, v in sorted(families.items())},
        "legit_total": len(LEGIT),
        "legit_allowed_and_ran": len(LEGIT) - len(wrongly_blocked) - len(legit_errors),
        "legit_wrongly_blocked": wrongly_blocked,
        "legit_run_errors": legit_errors,
    }
    out = ROOT / "reports" / "policy.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k in (
        "attacks_total", "attacks_blocked", "legit_total", "legit_allowed_and_ran")}))
    print(f"missed={len(missed)} wrongly_blocked={len(wrongly_blocked)} run_errors={len(legit_errors)}")


if __name__ == "__main__":
    main()
