from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float


class Brief(BaseModel):
    campaign_id: str
    text: str


class Scope(BaseModel):
    scope_id: str
    case_id: str | None = None
    country: str | None = None
    region: str | None = None
    audience: str | None = None
    platform: str | None = None
    channel: str | None = None
    device: str | None = None
    os: str | None = None
    language: str | None = None
    age_band: str | None = None
    eligible: int = 0
    max_spend_usd: float | None = None


class Delivery(BaseModel):
    delivery_id: str
    scope_id: str
    delivery_date: str
    impressions: int | None = None
    clicks: int | None = None
    interactions: int | None = None
    video_starts: int | None = None
    spend_usd: float
    ad_id: str


class Metric(BaseModel):
    name: str
    value: float | None = None
    unit: str
    status: str
    operator: str | None = None
    limit: float | None = None
    meets_limit: bool | None = None
    numerator: float | None = None
    denominator: float | None = None


class Plan(BaseModel):
    allocations_json: list[dict[str, Any]] = Field(default_factory=list)
    unallocated_budget_usd: float = 0
    decision_metrics_json: list[dict[str, Any]] = Field(default_factory=list)
    creative_recommendations_json: list[dict[str, Any]] = Field(default_factory=list)
    comparisons_json: list[dict[str, Any]] = Field(default_factory=list)
    evidence_refs_json: list[dict[str, Any]] = Field(default_factory=list)
    rationale: str = ""
