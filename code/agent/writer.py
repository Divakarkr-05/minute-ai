from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path

from .models import Plan, Request

HEADER = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]


def row(request: Request, plan: Plan) -> dict[str, str]:
    return {"case_id": request.case_id, "allocations_json": json.dumps(plan.allocations_json, ensure_ascii=False, separators=(",", ":")), "unallocated_budget_usd": f"{plan.unallocated_budget_usd:.2f}", "decision_metrics_json": json.dumps(plan.decision_metrics_json, ensure_ascii=False, separators=(",", ":")), "creative_recommendations_json": json.dumps(plan.creative_recommendations_json, ensure_ascii=False, separators=(",", ":")), "comparisons_json": json.dumps(plan.comparisons_json, ensure_ascii=False, separators=(",", ":")), "evidence_refs_json": json.dumps(plan.evidence_refs_json, ensure_ascii=False, separators=(",", ":")), "rationale": plan.rationale}


def write_output(path: Path, rows: Iterable[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)
