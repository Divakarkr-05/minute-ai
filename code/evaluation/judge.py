from __future__ import annotations

from typing import Any


def judge_claims(row: dict[str, Any]) -> tuple[str, str]:
    if row.get("violations"):
        return "FAIL", "; ".join(row["violations"][:3])
    if not row.get("allocations"):
        return "WARN", "No verified allocation; review is conservative or evidence is unavailable."
    return "PASS", "Structured row passed deterministic budget, scope, cutoff, cap, and secondary-limit checks."
