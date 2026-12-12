from __future__ import annotations

import sqlite3
from collections import defaultdict
from typing import Any

from .config import Settings
from .metrics import meets_limit
from .models import Request


def _db(settings: Settings, name: str) -> sqlite3.Connection:
    con = sqlite3.connect(settings.dataset / f"{name}.sqlite")
    con.row_factory = sqlite3.Row
    return con


def _latest(rows: list[sqlite3.Row], as_of: str, value: str) -> tuple[sqlite3.Row | None, bool]:
    eligible = [r for r in rows if r["reported_on"] and r["reported_on"] <= as_of]
    eligible.sort(key=lambda r: (r["reported_on"], r["report_id"]), reverse=True)
    chosen = eligible[0] if eligible else None
    pending = bool(chosen and chosen[value] is None and chosen["settles_on"] and chosen["settles_on"] > as_of)
    return chosen, pending


def analyze_ab_tests(settings: Settings, request: Request) -> list[dict[str, Any]]:
    with _db(settings, "case_scopes") as scopes_db:
        scope_ids = [r["scope_id"] for r in scopes_db.execute("SELECT scope_id FROM case_scopes WHERE case_id = ?", (request.case_id,)).fetchall()]
    deliveries: set[str] = set()
    with _db(settings, "delivery_report") as delivery_db:
        for scope_id in scope_ids:
            deliveries.update(r["delivery_id"] for r in delivery_db.execute("SELECT delivery_id FROM delivery_report WHERE scope_id = ? AND delivery_date <= ?", (scope_id, request.as_of)).fetchall())
    with _db(settings, "ab_tests") as ab_db:
        rows = ab_db.execute("SELECT * FROM ab_tests WHERE reported_on <= ? ORDER BY comparison_id, arm_id, delivery_id", (request.as_of,)).fetchall()
    grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        if row["delivery_id"] in deliveries: grouped[row["comparison_id"]].append(row)
    result = []
    for comparison_id, comparison_rows in grouped.items():
        arms = []
        for arm_id in sorted({r["arm_id"] for r in comparison_rows}):
            arm_rows = [r for r in comparison_rows if r["arm_id"] == arm_id]
            delivery_ids = [r["delivery_id"] for r in arm_rows]
            spend = 0.0; primary = 0; primary_seen = False; primary_pending = False; sec_num = 0; sec_den = 0; sec_seen = False; sec_pending = False; primary_sources = []; secondary_sources = []
            with _db(settings, "delivery_report") as delivery_db, _db(settings, "outcome_reports") as outcome_db, _db(settings, "secondary_reports") as secondary_db:
                for delivery_id in delivery_ids:
                    delivery = delivery_db.execute("SELECT spend_usd FROM delivery_report WHERE delivery_id = ?", (delivery_id,)).fetchone(); spend += float(delivery["spend_usd"]) if delivery else 0
                    chosen, pending = _latest(outcome_db.execute("SELECT * FROM outcome_reports WHERE delivery_id = ? AND event = ?", (delivery_id, request.success_event)).fetchall(), request.as_of, "count")
                    if chosen and chosen["count"] is not None: primary += int(chosen["count"]); primary_seen = True; primary_sources.append(chosen["report_id"])
                    primary_pending |= pending
                    chosen, pending = _latest(secondary_db.execute("SELECT * FROM secondary_reports WHERE delivery_id = ? AND metric = ?", (delivery_id, request.secondary_metric)).fetchall(), request.as_of, "numerator")
                    if chosen and chosen["numerator"] is not None and chosen["denominator"] is not None: sec_num += int(chosen["numerator"]); sec_den += int(chosen["denominator"]); sec_seen = True; secondary_sources.append(chosen["report_id"])
                    sec_pending |= pending
            sec_value = round(100 * sec_num / sec_den, 2) if sec_seen and sec_den else None
            arms.append({"arm_id": arm_id, "delivery_ids": delivery_ids, "spend_usd": round(spend, 2), "qualifying_outcomes": primary if primary_seen else None, "primary_status": "pending" if primary_pending else ("confirmed" if primary_seen else "unavailable"), "cost_per_outcome": round(spend / primary, 2) if primary_seen and primary else None, "secondary_numerator": sec_num if sec_seen else None, "secondary_denominator": sec_den if sec_seen else None, "secondary_value_pct": sec_value, "secondary_status": "pending" if sec_pending else ("confirmed" if sec_seen else "unavailable"), "meets_limit": meets_limit(sec_value, "confirmed" if sec_seen and not sec_pending else "pending", request.secondary_operator, request.secondary_limit_pct), "primary_source_ids": primary_sources, "secondary_source_ids": secondary_sources, "changed_element": arm_rows[0]["changed_element"], "held_fixed": arm_rows[0]["held_fixed"]})
        varied = {a["changed_element"] for a in arms}; held = {a["held_fixed"] for a in arms}; held_text = " ".join(held).lower(); isolated = len(varied) == 1 and all(term in held_text for term in ("audience", "placement", "offer", "spend"))
        result.append({"comparison_id": comparison_id, "arms": arms, "classification": "isolated" if isolated else "full-ad", "varied": sorted(varied), "held_fixed": sorted(held)})
    return result
