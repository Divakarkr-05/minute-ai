from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

from agent.config import Settings
from agent.models import Plan, Request


def _db(settings: Settings, name: str) -> sqlite3.Connection:
    con = sqlite3.connect(settings.dataset / f"{name}.sqlite")
    con.row_factory = sqlite3.Row
    return con


def _latest(rows: list[sqlite3.Row], as_of: str, value_key: str) -> tuple[sqlite3.Row | None, bool]:
    eligible = [r for r in rows if r["reported_on"] and r["reported_on"] <= as_of]
    eligible.sort(key=lambda r: (r["reported_on"], r["report_id"]), reverse=True)
    chosen = eligible[0] if eligible else None
    pending = bool(chosen and chosen[value_key] is None and chosen["settles_on"] and chosen["settles_on"] > as_of)
    return chosen, pending


def _option(settings: Settings, request: Request, scope_id: str, ad_id: str) -> dict[str, Any]:
    with _db(settings, "case_scopes") as con:
        scope = con.execute("SELECT * FROM case_scopes WHERE scope_id = ? AND case_id = ?", (scope_id, request.case_id)).fetchone()
    with _db(settings, "delivery_report") as con:
        deliveries = con.execute("SELECT * FROM delivery_report WHERE scope_id = ? AND ad_id = ? AND delivery_date <= ?", (scope_id, ad_id, request.as_of)).fetchall()
    spend = sum(float(d["spend_usd"]) for d in deliveries)
    primary = 0; primary_seen = False; primary_pending = False; secondary_num = 0; secondary_den = 0; secondary_seen = False; secondary_pending = False
    with _db(settings, "outcome_reports") as outcomes, _db(settings, "secondary_reports") as secondary:
        for delivery in deliveries:
            chosen, pending = _latest(outcomes.execute("SELECT * FROM outcome_reports WHERE delivery_id = ? AND event = ?", (delivery["delivery_id"], request.success_event)).fetchall(), request.as_of, "count")
            if chosen and chosen["count"] is not None: primary += int(chosen["count"]); primary_seen = True
            primary_pending |= pending
            chosen, pending = _latest(secondary.execute("SELECT * FROM secondary_reports WHERE delivery_id = ? AND metric = ?", (delivery["delivery_id"], request.secondary_metric)).fetchall(), request.as_of, "numerator")
            if chosen and chosen["numerator"] is not None and chosen["denominator"] is not None:
                secondary_num += int(chosen["numerator"]); secondary_den += int(chosen["denominator"]); secondary_seen = True
            secondary_pending |= pending
    sec_value = 100 * secondary_num / secondary_den if secondary_seen and secondary_den else None
    sec_status = "pending" if secondary_pending else ("confirmed" if secondary_seen else "unavailable")
    primary_status = "pending" if primary_pending else ("confirmed" if primary_seen else "unavailable")
    with _db(settings, "ad_limits") as con:
        limit = con.execute("SELECT * FROM ad_limits WHERE scope_id = ? AND ad_id = ? AND effective_on <= ? AND reported_on <= ? ORDER BY effective_on DESC, reported_on DESC, limit_id DESC", (scope_id, ad_id, request.as_of, request.as_of)).fetchone()
    observed = spend / primary if primary else None
    caps = [x for x in [scope["max_spend_usd"] if scope else None, limit["max_spend_usd"] if limit else None] if x is not None]
    if limit and limit["remaining_capacity"] is not None and observed is not None: caps.append(float(limit["remaining_capacity"]) * observed)
    return {"scope": scope, "spend": spend, "primary": primary, "primary_status": primary_status, "secondary": sec_value, "secondary_status": sec_status, "limit": limit, "cap": min(caps) if caps else float("inf")}


def _source_exists(settings: Settings, source_id: str) -> bool:
    tables = [("case_scopes", "scope_id"), ("ads", "ad_id"), ("delivery_report", "delivery_id"), ("outcome_reports", "report_id"), ("secondary_reports", "report_id"), ("ad_limits", "limit_id"), ("ab_tests", "comparison_id"), ("video_segment_metrics", "segment_report_id")]
    for table, column in tables:
        with _db(settings, table) as con:
            if con.execute(f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (source_id,)).fetchone(): return True
    return False


def _parse_plan(output_row: dict[str, str]) -> Plan:
    return Plan(allocations_json=json.loads(output_row["allocations_json"]), unallocated_budget_usd=float(output_row["unallocated_budget_usd"]), decision_metrics_json=json.loads(output_row["decision_metrics_json"]), creative_recommendations_json=json.loads(output_row["creative_recommendations_json"]), comparisons_json=json.loads(output_row["comparisons_json"]), evidence_refs_json=json.loads(output_row["evidence_refs_json"]), rationale=output_row["rationale"])


def check_row(settings: Settings, output_row: dict[str, str], request: Request | None = None) -> list[str]:
    if request is None:
        with (settings.dataset / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
            request = next(Request.model_validate(row) for row in csv.DictReader(handle) if row["case_id"] == output_row["case_id"])
    try: plan = _parse_plan(output_row)
    except Exception as exc:  # noqa: BLE001
        return [f"schema parse failed: {type(exc).__name__}"]
    violations: list[str] = []
    total = sum(float(a.get("allocation_usd", 0)) for a in plan.allocations_json)
    if total > request.budget_usd + 1e-9: violations.append("allocation sum exceeds budget")
    if round(request.budget_usd - total, 2) != round(plan.unallocated_budget_usd, 2): violations.append("unallocated budget mismatch")
    allocated = {(a.get("ad_variant_id"), a.get("scope", {}).get("scope_id")) for a in plan.allocations_json}
    options: list[tuple[str, str, dict[str, Any]]] = []
    with _db(settings, "case_scopes") as con:
        scopes = con.execute("SELECT scope_id FROM case_scopes WHERE case_id = ? AND eligible = 1", (request.case_id,)).fetchall()
    with _db(settings, "ads") as con:
        ads = [r["ad_id"] for r in con.execute("SELECT ad_id FROM ads WHERE campaign_id = ?", (request.campaign_id,)).fetchall()]
    for scope in scopes:
        for ad_id in ads:
            option = _option(settings, request, scope["scope_id"], ad_id)
            if option["primary_status"] == "confirmed" and option["secondary_status"] == "confirmed" and option["secondary"] is not None:
                meets = {"<=": option["secondary"] <= request.secondary_limit_pct, "<": option["secondary"] < request.secondary_limit_pct, ">=": option["secondary"] >= request.secondary_limit_pct, ">": option["secondary"] > request.secondary_limit_pct}.get(request.secondary_operator, False)
                if meets and option["primary"] > 0 and option["cap"] > 0: options.append((ad_id, scope["scope_id"], option))
    for allocation in plan.allocations_json:
        key = (allocation.get("ad_variant_id"), allocation.get("scope", {}).get("scope_id")); option = _option(settings, request, key[1], key[0]) if key[1] else None
        if not option or not option["scope"] or not option["scope"]["eligible"]: violations.append(f"ineligible or unknown scope {key[1]}"); continue
        if float(allocation.get("allocation_usd", 0)) < 0: violations.append(f"negative allocation {key}")
        if float(allocation.get("allocation_usd", 0)) > option["cap"] + 1e-9: violations.append(f"cap violation {key}")
        if option["primary_status"] != "confirmed" or option["secondary_status"] != "confirmed": violations.append(f"pending/unavailable funding {key}")
        if option["secondary"] is None: violations.append(f"missing secondary metric {key}")
    funded_scopes = {scope_id for _, scope_id in allocated}
    # A plan that spends the entire request budget may legitimately leave a
    # second eligible scope unfunded; the budget, not option count, is the
    # binding constraint. Only flag under-allocation when spend remains.
    if options and total < request.budget_usd - 1e-9 and any(scope_id not in funded_scopes for _, scope_id, _ in options):
        violations.append("unjustified under-allocation: settled limit-passing option existed")
    for ref in plan.evidence_refs_json:
        source_id = str(ref.get("source_id"))
        if source_id != request.case_id and not _source_exists(settings, source_id): violations.append(f"unknown cited source {source_id}")
    return violations


def read_output(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle: return list(csv.DictReader(handle))
