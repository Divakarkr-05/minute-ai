from __future__ import annotations

import json
import re
from typing import Any

from .config import Settings
from .llm import LLM
from .media import inspect_creative, inspect_creative_with_gemini
from .metrics import (
    cost_per_outcome,
    meets_limit,
    rate,
    signed_net_value,
    spend_ceiling,
)
from .models import Brief, Plan, Request
from .test_planning import plan_test
from .tools import get_request_packet


def _cap(row: dict[str, Any], request_budget: float = float("inf")) -> float:
    limit = row.get("limit") or {}
    observed = row.get("spend_usd", 0) / row["primary_count"] if row.get("primary_count") else None
    return spend_ceiling(request_budget, row["scope"].get("max_spend_usd"), limit.get("max_spend_usd"), limit.get("remaining_capacity"), observed)


def _signed_values(request: Request) -> dict[str, float]:
    values: dict[str, float] = {}
    for match in re.finditer(r"\$(-?\d+(?:\.\d+)?)\s*(?:per|/)?\s*(?:qualifying|retained|fulfilled)?[^.]{0,80}?\b(ad_[A-Za-z0-9_-]+)\b", request.question, re.IGNORECASE):
        values[match.group(2)] = float(match.group(1))
    return values


def _net_value(row: dict[str, Any], request: Request) -> float | None:
    values = _signed_values(request)
    ad_id = row["ad"]["ad_id"]
    contribution = values.get(ad_id)
    if contribution is None:
        raw = getattr(request, "outcome_value_usd", 0) or 0
        contribution = float(raw) if str(raw).strip() else 0.0
    raw_incentive = getattr(request, "incentive_cost_usd", 0) or 0
    incentive = float(raw_incentive) if str(raw_incentive).strip() else 0.0
    return signed_net_value(row.get("primary_count"), row.get("spend_usd", 0), contribution, incentive)


def _primary(row: dict[str, Any], request: Request) -> dict[str, Any]:
    if request.objective == "max_confirmed_outcomes":
        return {"name": request.success_event, "value": row.get("primary_count"), "unit": "count", "status": row.get("primary_status", "unavailable")}
    if request.objective == "net_value":
        return {"name": "net_value", "value": _net_value(row, request), "unit": "USD", "status": row.get("primary_status", "unavailable")}
    return cost_per_outcome(row.get("spend_usd", 0), row.get("primary_count"), row.get("primary_status", "unavailable"))


def _candidate_rows(packet: dict[str, Any], request: Request) -> list[dict[str, Any]]:
    candidates = []
    for row in packet["performance"]:
        if not row["scope"].get("eligible"):
            continue
        primary = _primary(row, request)
        secondary = rate(row.get("secondary_numerator"), row.get("secondary_denominator"), request.secondary_metric, status=row.get("secondary_status", "unavailable"))
        secondary.update({"operator": request.secondary_operator, "limit": request.secondary_limit_pct, "meets_limit": meets_limit(secondary.get("value"), secondary.get("status", "unavailable"), request.secondary_operator, request.secondary_limit_pct)})
        row = dict(row); row["primary"] = primary; row["secondary"] = secondary
        row["fundable"] = bool(row.get("primary_status") == "confirmed" and row.get("secondary_status") == "confirmed" and row["secondary"].get("meets_limit") is True and _cap(row) > 0 and (row.get("primary_count") or 0) > 0)
        if request.objective == "max_confirmed_outcomes": row["rank"] = -(row.get("primary_count") or -1)
        elif request.objective == "net_value":
            value = _net_value(row, request)
            row["rank"] = -(value / max(row.get("spend_usd") or 1, 1)) if value is not None else 10**9
        else: row["rank"] = row["primary"].get("value") if row["primary"].get("value") is not None else 10**9
        candidates.append(row)
    return candidates


def deterministic_plan(settings: Settings, request: Request, packet: dict[str, Any], llm: LLM | None = None) -> Plan:
    rows = _candidate_rows(packet, request)
    by_scope: dict[str, list[dict[str, Any]]] = {}
    for row in rows: by_scope.setdefault(row["scope"]["scope_id"], []).append(row)
    options = [min([x for x in items if x["fundable"]], key=lambda x: x["rank"]) for items in by_scope.values() if any(x["fundable"] for x in items)]
    options.sort(key=lambda x: x["rank"])
    remaining = float(request.budget_usd); allocations = []
    for row in options:
        if not row["fundable"] or remaining <= 0: continue
        amount = min(remaining, _cap(row, remaining))
        if amount <= 0: continue
        allocations.append({"ad_variant_id": row["ad"]["ad_id"], "scope": {"scope_id": row["scope"]["scope_id"]}, "allocation_usd": round(amount, 2)})
        remaining -= amount
    metrics = []
    refs = [{"source_id": request.case_id, "detail": request.question[:180]}]
    for row in sorted(rows, key=lambda x: (x["scope"]["scope_id"], x["ad"]["ad_id"])):
        metrics.append({"ad_variant_id": row["ad"]["ad_id"], "scope": {"scope_id": row["scope"]["scope_id"]}, "primary": row["primary"], "secondary": row["secondary"]})
        refs.append({"source_id": row["scope"]["scope_id"], "detail": "eligibility, market, audience, and scope cap"})
        for source in row.get("primary_sources", []) + row.get("secondary_sources", []): refs.append({"source_id": source, "detail": "reported metric used at the as_of cutoff"})
        if row.get("limit"): refs.append({"source_id": row["limit"]["limit_id"], "detail": "effective ad-by-scope spending limit"})
    creatives: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    if re.search(r"creative|test|edit|opening|copy|image|video|message|frame|visible", request.question, re.IGNORECASE):
        selected = options[0] if options else (rows[0] if rows else None)
        if selected:
            ad = selected["ad"]
            creative = inspect_creative(settings, ad)
            observation = None
            if llm and re.search(r"image|video|visual|opening|frame|shown", request.question, re.IGNORECASE):
                observation = inspect_creative_with_gemini(settings, ad, request.question, None, llm, request.case_id)
            creatives.append({"ad_variant_id": ad["ad_id"], "element": "copy or opening", "proposed_change": "Test a clearer qualifying-outcome cue while keeping the offer, CTA, audience, and placement fixed.", "reference": (ad.get("ad_copy") or "").split(".")[0], "reason": "The request asks for a creative decision; the exact ad copy and CTA are retained as the baseline.", "source_id": ad["ad_id"]})
            if observation:
                creatives[-1]["observation"] = observation
            refs.append({"source_id": ad["ad_id"], "detail": f"copy: {(creative.get('copy') or '')[:120]}"})
        for comparison in packet["comparisons"]:
            selected_deliveries = {x["delivery_id"] for x in selected.get("deliveries", [])} if selected else set()
            if selected and any(selected_deliveries.intersection(arm.get("delivery_ids", [])) for arm in comparison["arms"]):
                arms = comparison["arms"]
                comparisons.append({"status": "analyzed", "comparison_id": comparison["comparison_id"], "arms": sorted({a["arm_id"] for a in arms}), "varied": comparison["varied"], "held_fixed": comparison["held_fixed"], "classification": comparison["classification"], "arm_results": arms, "finding": "Completed comparison was pooled by arm before calculating cost and secondary rates; allocation follows settled, limit-passing evidence."})
                refs.append({"source_id": comparison["comparison_id"], "detail": "completed comparison design and arm assignments"})
    if not comparisons and creatives and "test" in request.question.lower():
        comparisons.append({"status": "proposed", "comparison_id": None, "arms": ["current creative", "qualifying-outcome cue earlier"], "varied": ["opening or copy cue"], "held_fixed": ["audience", "offer", "CTA", "placement", "spend per arm"], "decision_rule": f"Switch only if the new arm improves {request.success_event} efficiency and remains {request.secondary_operator} {request.secondary_limit_pct}% on {request.secondary_metric}.", **plan_test(request, Brief.model_validate(packet["brief"]), sum(a["allocation_usd"] for a in allocations))})
    if allocations:
        rationale = f"Fund only eligible placements with settled {request.secondary_metric} results that meet the {request.secondary_operator} {request.secondary_limit_pct}% limit; rank the remaining options by the requested {request.objective} metric. Leave ${remaining:.2f} unsupported or beyond signed capacity."
    else:
        rationale = f"Hold the rollout because no eligible placement has settled evidence that both supports the primary objective and meets the {request.secondary_metric} limit at the as_of cutoff. Revisit when pending evidence settles."
    return Plan(allocations_json=allocations, unallocated_budget_usd=round(remaining, 2), decision_metrics_json=metrics, creative_recommendations_json=creatives, comparisons_json=comparisons, evidence_refs_json=refs, rationale=rationale)


def plan_case(settings: Settings, request: Request, llm: LLM | None = None) -> tuple[Plan, dict[str, Any]]:
    packet = get_request_packet(settings, request)
    draft: dict[str, Any] | None = None
    if llm:
        # Media inspection is dispatched separately through observe_media.  Do
        # not advertise an un-dispatched tool in this planning call: Gemini may
        # correctly return a function_call part, but there is no tool result to
        # send back in this context and the planner would receive no text.
        planner_system = """You are the evidence and creative-reasoning layer of a marketing budget planner.
Use only the supplied request packet. Do not calculate allocations, override eligibility, infer missing metrics, or change secondary limits; Python owns those decisions.
Interpret the supplied completed comparisons, explain pending evidence, and make concrete creative recommendations grounded in supplied copy/media observations.
Return JSON matching the requested schema with exactly these keys: creative_recommendations_json (array), comparisons_json (array), rationale (string).
The rationale must mention the strongest evidence, the relevant comparison IDs or pending status when applicable, and why the deterministic allocation is safe under the client's constraints.
"""
        planner_user = json.dumps({"request": request.model_dump(), "brief": packet["brief"], "scopes": packet["scopes"], "performance": packet["performance"], "comparisons": packet["comparisons"]}, ensure_ascii=False, default=str)
        draft = llm.complete(planner_system, planner_user, request.case_id)
    plan = deterministic_plan(settings, request, packet, llm)
    if llm and isinstance(draft, dict):
        applied: list[str] = []
        valid_ads = {row["ad"]["ad_id"] for row in packet["performance"]}
        valid_comparisons = {item["comparison_id"] for item in packet["comparisons"]}
        creative = [item for item in draft.get("creative_recommendations_json", []) if isinstance(item, dict) and item.get("ad_variant_id") in valid_ads]
        comparisons = [item for item in draft.get("comparisons_json", []) if isinstance(item, dict) and (item.get("comparison_id") in valid_comparisons or item.get("status") == "proposed")]
        if creative:
            plan.creative_recommendations_json = creative
            applied.append("creative_recommendations_json")
        if comparisons:
            plan.comparisons_json = comparisons
            applied.append("comparisons_json")
        if isinstance(draft.get("rationale"), str) and draft["rationale"]: plan.rationale = draft["rationale"]
        if isinstance(draft.get("rationale"), str) and draft["rationale"]: applied.append("rationale")
        if applied:
            llm.trace.add("llm_applied", {"case_id": request.case_id, "fields": applied, "arithmetic_authoritative": True})
        elif draft.get("_function_calls"):
            llm.trace.add("llm_ignored", {"case_id": request.case_id, "reason": "function_call_without_text_in_planning_response", "arithmetic_authoritative": True})
        else:
            llm.trace.add("llm_ignored", {"case_id": request.case_id, "reason": "no_supported_planning_fields", "arithmetic_authoritative": True})
    return plan, packet
