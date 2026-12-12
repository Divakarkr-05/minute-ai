from __future__ import annotations

from typing import Any

from .metrics import meets_limit, rate, spend_ceiling
from .models import Plan, Request


def verify(request: Request, plan: Plan, packet: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    if round(sum(float(a.get("allocation_usd", 0)) for a in plan.allocations_json), 2) > round(request.budget_usd, 2): violations.append("allocation sum exceeds request budget")
    expected = round(request.budget_usd - sum(float(a.get("allocation_usd", 0)) for a in plan.allocations_json), 2)
    if round(plan.unallocated_budget_usd, 2) != expected: violations.append(f"unallocated_budget_usd must equal {expected:.2f}")
    perf = {(r["ad"]["ad_id"], r["scope"]["scope_id"]): r for r in packet["performance"]}
    scopes = {s["scope_id"]: s for s in packet["scopes"]}
    for allocation in plan.allocations_json:
        ad_id, scope_id, amount = allocation.get("ad_variant_id"), allocation.get("scope", {}).get("scope_id"), float(allocation.get("allocation_usd", 0))
        if amount < 0: violations.append(f"negative allocation {ad_id}/{scope_id}")
        if scope_id not in scopes or not scopes[scope_id].get("eligible"): violations.append(f"ineligible or unknown scope {scope_id}")
        row = perf.get((ad_id, scope_id))
        if not row: violations.append(f"no performance evidence for {ad_id}/{scope_id}"); continue
        limit = row.get("limit") or {}
        observed = row.get("spend_usd", 0) / row["primary_count"] if row.get("primary_count") else None
        cap = spend_ceiling(float("inf"), row["scope"].get("max_spend_usd"), limit.get("max_spend_usd"), limit.get("remaining_capacity"), observed)
        if amount > float(cap) + 1e-9: violations.append(f"allocation exceeds signed cap for {ad_id}/{scope_id}")
        secondary = rate(row.get("secondary_numerator"), row.get("secondary_denominator"), request.secondary_metric, status=row.get("secondary_status", "unavailable"))
        secondary_ok = meets_limit(secondary.get("value"), secondary.get("status", "unavailable"), request.secondary_operator, request.secondary_limit_pct)
        if not (row.get("primary_status") == "confirmed" and row.get("secondary_status") == "confirmed" and secondary_ok is True): violations.append(f"allocation relies on unsettled or limit-failing evidence for {ad_id}/{scope_id}")
    valid_sources = {request.case_id} | {s["scope_id"] for s in packet["scopes"]}
    valid_sources |= {r["ad"]["ad_id"] for r in packet["performance"]}
    for row in packet["performance"]: valid_sources |= set(row.get("primary_sources", [])) | set(row.get("secondary_sources", [])); valid_sources.add(row["limit"]["limit_id"]) if row.get("limit") else None
    valid_sources |= {c["comparison_id"] for c in packet["comparisons"]}
    for ref in plan.evidence_refs_json:
        if ref.get("source_id") not in valid_sources: violations.append(f"unknown cited source {ref.get('source_id')}")
    ads = {a["ad_id"]: a for a in packet.get("ads", [])}
    for creative in plan.creative_recommendations_json:
        ad = ads.get(creative.get("ad_variant_id"))
        reference = creative.get("reference")
        if ad and reference and reference not in (ad.get("ad_copy") or ""):
            violations.append(f"creative reference not found for {creative.get('ad_variant_id')}")
    return violations


def safe_plan(request: Request) -> Plan:
    return Plan(unallocated_budget_usd=round(request.budget_usd, 2), rationale="No safe verified allocation was available at the cutoff; the full budget remains unallocated until eligible, settled, limit-passing evidence is available.")
