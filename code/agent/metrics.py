from __future__ import annotations

from datetime import date
from typing import Any


def spend_ceiling(request_budget: float, scope_cap: float | None = None, ad_cap: float | None = None, remaining_capacity: float | None = None, observed_cost_per_unit: float | None = None) -> float:
    """Minimum of present monetary limits; remaining_capacity is a unit count."""
    limits = [request_budget]
    if scope_cap is not None:
        limits.append(float(scope_cap))
    if ad_cap is not None:
        limits.append(float(ad_cap))
    if remaining_capacity is not None and observed_cost_per_unit is not None:
        limits.append(float(remaining_capacity) * float(observed_cost_per_unit))
    return min(limits)


def signed_net_value(outcomes: int | None, spend: float, contribution_per_unit: float, incentive_cost_per_unit: float = 0.0) -> float | None:
    if outcomes is None:
        return None
    return round((float(outcomes) * (contribution_per_unit - incentive_cost_per_unit)) - float(spend), 2)


def cost_per_outcome(spend: float, outcomes: int | None, status: str = "confirmed") -> dict[str, Any]:
    if outcomes in (None, 0):
        return {"name": "cost_per_outcome", "value": None, "unit": "USD", "status": "unavailable" if outcomes == 0 else status}
    return {"name": "cost_per_outcome", "value": round(spend / outcomes, 2), "unit": "USD", "status": status}


def rate(numerator: int | None, denominator: int | None, name: str, window_days: int | None = None, status: str = "confirmed") -> dict[str, Any]:
    if denominator in (None, 0) or numerator is None:
        return {"name": name, "value": None, "unit": "percent", "status": "unavailable" if denominator == 0 else status, "numerator": numerator, "denominator": denominator}
    return {"name": name, "value": round(100 * numerator / denominator, 2), "unit": "percent", "status": status, "numerator": numerator, "denominator": denominator}


def meets_limit(value: float | None, status: str, operator: str, limit: float) -> bool | None:
    if value is None or status != "confirmed":
        return None
    return {"<=": value <= limit, "<": value < limit, ">=": value >= limit, ">": value > limit}.get(operator)


def pooled_rate(rows: list[tuple[int | None, int | None]]) -> tuple[int | None, int | None]:
    valid = [(n, d) for n, d in rows if n is not None and d is not None]
    return (sum(n for n, _ in valid), sum(d for _, d in valid)) if valid else (None, None)


def calc_test_cost(arm_costs: list[float], one_time_fees: list[float] | None = None) -> float:
    return round(sum(arm_costs) + sum(one_time_fees or []), 2)


def fits_deadline(delivery_days: int, reporting_days: int, as_of: str, deadline: str) -> bool:
    return delivery_days + reporting_days <= (date.fromisoformat(deadline) - date.fromisoformat(as_of)).days
