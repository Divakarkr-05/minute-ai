from __future__ import annotations

from typing import Any

from .ab_analysis import analyze_ab_tests
from .config import Settings
from .models import Request
from .retrieval import (
    get_brief,
    get_limits,
    get_video_segments,
    list_ads,
    list_scopes,
    query_performance,
)


def get_request_packet(settings: Settings, request: Request) -> dict[str, Any]:
    return {"request": request.model_dump(), "brief": get_brief(settings, request.campaign_id).model_dump(), "scopes": [s.model_dump() for s in list_scopes(settings, request.case_id)], "ads": list_ads(settings, request.campaign_id), "performance": query_performance(settings, request), "comparisons": analyze_ab_tests(settings, request)}


def get_limits_tool(settings: Settings, scope_id: str, ad_id: str, as_of: str) -> dict[str, Any] | None:
    return get_limits(settings, scope_id, ad_id, as_of)


def get_video_segments_tool(settings: Settings, delivery_id: str, as_of: str) -> list[dict[str, Any]]:
    return get_video_segments(settings, delivery_id, as_of)
