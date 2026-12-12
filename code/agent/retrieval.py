from __future__ import annotations

import csv
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

from .config import Settings
from .models import Brief, Delivery, Request, Scope


def _db(settings: Settings, name: str) -> sqlite3.Connection:
    con = sqlite3.connect(settings.dataset / f"{name}.sqlite")
    con.row_factory = sqlite3.Row
    return con


def load_requests(settings: Settings, path: Path | None = None) -> list[Request]:
    source = path or settings.dataset / "marketing_requests.csv"
    with source.open(encoding="utf-8", newline="") as handle:
        return [Request.model_validate(row) for row in csv.DictReader(handle)]


def get_request(settings: Settings, case_id: str, path: Path | None = None) -> Request:
    for request in load_requests(settings, path):
        if request.case_id == case_id:
            return request
    raise KeyError(case_id)


def get_brief(settings: Settings, campaign_id: str) -> Brief:
    for path in (settings.dataset / "campaign_briefs").glob("*.md"):
        text = path.read_text(encoding="utf-8")
        if f"`{campaign_id}`" in text:
            return Brief(campaign_id=campaign_id, text=text)
    raise KeyError(campaign_id)


def list_scopes(settings: Settings, case_id: str) -> list[Scope]:
    with _db(settings, "case_scopes") as con:
        rows = con.execute("SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id", (case_id,)).fetchall()
    return [Scope.model_validate(dict(row)) for row in rows]


def list_ads(settings: Settings, campaign_id: str) -> list[dict[str, Any]]:
    with _db(settings, "ads") as con:
        rows = con.execute("SELECT * FROM ads WHERE campaign_id = ? OR ad_source = ? ORDER BY ad_id", (campaign_id, "peer")).fetchall()
    return [dict(row) for row in rows]


def _cutoff(as_of: str) -> str:
    return date.fromisoformat(as_of).isoformat()


def get_deliveries(settings: Settings, scope_id: str, as_of: str) -> list[Delivery]:
    with _db(settings, "delivery_report") as con:
        rows = con.execute("SELECT * FROM delivery_report WHERE scope_id = ? AND delivery_date <= ? ORDER BY delivery_date, delivery_id", (scope_id, _cutoff(as_of))).fetchall()
    return [Delivery.model_validate(dict(row)) for row in rows]


def get_limits(settings: Settings, scope_id: str, ad_id: str, as_of: str) -> dict[str, Any] | None:
    with _db(settings, "ad_limits") as con:
        rows = con.execute("SELECT * FROM ad_limits WHERE scope_id = ? AND ad_id = ? AND effective_on <= ? AND reported_on <= ? ORDER BY effective_on DESC, reported_on DESC, limit_id DESC", (scope_id, ad_id, _cutoff(as_of), _cutoff(as_of))).fetchall()
    return dict(rows[0]) if rows else None


def _latest(rows: Iterable[sqlite3.Row], as_of: str, key: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    eligible = [dict(row) for row in rows if row["reported_on"] and row["reported_on"] <= as_of]
    eligible.sort(key=lambda row: (row["reported_on"], row[key] if row.get(key) is not None else -1), reverse=True)
    future = [dict(row) for row in rows if row["reported_on"] and row["reported_on"] > as_of]
    future.sort(key=lambda row: row["reported_on"])
    return (eligible[0] if eligible else None, future[0] if future else None)


def query_performance(settings: Settings, request: Request) -> list[dict[str, Any]]:
    scopes = list_scopes(settings, request.case_id)
    with _db(settings, "ads") as ads_con:
        ads = {row["ad_id"]: dict(row) for row in ads_con.execute("SELECT * FROM ads WHERE campaign_id = ?", (request.campaign_id,)).fetchall()}
    result: list[dict[str, Any]] = []
    with _db(settings, "outcome_reports") as outcomes_con, _db(settings, "secondary_reports") as secondary_con:
        for scope in scopes:
            deliveries = get_deliveries(settings, scope.scope_id, request.as_of)
            by_ad: dict[str, list[Delivery]] = defaultdict(list)
            for delivery in deliveries:
                if delivery.ad_id in ads:
                    by_ad[delivery.ad_id].append(delivery)
            for ad_id, ad_deliveries in by_ad.items():
                spend = sum(d.spend_usd for d in ad_deliveries)
                primary_total = 0
                primary_seen = False
                primary_pending = False
                primary_sources: list[str] = []
                secondary_num = 0
                secondary_den = 0
                secondary_seen = False
                secondary_pending = False
                secondary_sources: list[str] = []
                deliveries_payload: list[dict[str, Any]] = []
                for delivery in ad_deliveries:
                    orows = outcomes_con.execute("SELECT * FROM outcome_reports WHERE delivery_id = ? AND event = ? ORDER BY reported_on, report_id", (delivery.delivery_id, request.success_event)).fetchall()
                    chosen, _future = _latest(orows, request.as_of, "count")
                    if chosen and chosen["count"] is not None:
                        primary_seen = True
                        primary_total += int(chosen["count"])
                        primary_sources.append(chosen["report_id"])
                    elif chosen and chosen["settles_on"] and chosen["settles_on"] > request.as_of:
                        primary_pending = True
                    srows = secondary_con.execute("SELECT * FROM secondary_reports WHERE delivery_id = ? AND metric = ? ORDER BY reported_on, report_id", (delivery.delivery_id, request.secondary_metric)).fetchall()
                    schosen, _sfuture = _latest(srows, request.as_of, "numerator")
                    if schosen and schosen["numerator"] is not None and schosen["denominator"] is not None:
                        secondary_seen = True
                        secondary_num += int(schosen["numerator"])
                        secondary_den += int(schosen["denominator"])
                        secondary_sources.append(schosen["report_id"])
                    elif schosen and schosen["settles_on"] and schosen["settles_on"] > request.as_of:
                        secondary_pending = True
                    deliveries_payload.append({"delivery_id": delivery.delivery_id, "spend_usd": delivery.spend_usd, "primary_report_id": chosen["report_id"] if chosen else None, "secondary_report_id": schosen["report_id"] if schosen else None})
                result.append({"ad": ads[ad_id], "scope": scope.model_dump(), "spend_usd": spend, "primary_count": primary_total if primary_seen else None, "primary_status": "confirmed" if primary_seen and not primary_pending else ("pending" if primary_pending else "unavailable"), "primary_sources": primary_sources, "secondary_numerator": secondary_num if secondary_seen else None, "secondary_denominator": secondary_den if secondary_seen else None, "secondary_status": "confirmed" if secondary_seen and not secondary_pending else ("pending" if secondary_pending else "unavailable"), "secondary_sources": secondary_sources, "deliveries": deliveries_payload, "limit": get_limits(settings, scope.scope_id, ad_id, request.as_of)})
    return result


def get_ab_tests(settings: Settings, request: Request) -> list[dict[str, Any]]:
    with _db(settings, "ab_tests") as con:
        rows = con.execute("SELECT * FROM ab_tests WHERE reported_on <= ? ORDER BY comparison_id, arm_id, delivery_id", (_cutoff(request.as_of),)).fetchall()
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["comparison_id"]].append(dict(row))
    return [{"comparison_id": key, "arms": value} for key, value in groups.items()]


def get_video_segments(settings: Settings, delivery_id: str, as_of: str) -> list[dict[str, Any]]:
    with _db(settings, "video_segment_metrics") as con:
        rows = con.execute("SELECT * FROM video_segment_metrics WHERE delivery_id = ? AND reported_on <= ? ORDER BY segment_start_ms", (delivery_id, _cutoff(as_of))).fetchall()
    return [dict(row) for row in rows]
