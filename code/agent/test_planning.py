from __future__ import annotations

import re
from typing import Any

from .metrics import calc_test_cost, fits_deadline
from .models import Brief, Request


def _money(pattern: str, text: str) -> list[float]:
    return [float(x) for x in re.findall(pattern, text, re.IGNORECASE)]


def plan_test(request: Request, brief: Brief, rollout_usd: float, delivery_days: int = 1, reporting_days: int = 1) -> dict[str, Any]:
    arm_prices = _money(r"\$(\d+(?:\.\d+)?)\s+(?:of\s+media\s+)?(?:per|for each)\s+arm", request.question)
    if not arm_prices:
        arm_prices = _money(r"(\d+(?:\.\d+)?)\s*(?:USD|dollars?)\s+(?:per|for each)\s+arm", request.question)
    if not arm_prices:
        arm_prices = [0.0, 0.0]
    elif len(arm_prices) == 1:
        arm_prices = arm_prices * 2
    fees = _money(r"(?:one[- ]time|setup|fixed)\s+fee\s+\$(\d+(?:\.\d+)?)", request.question)
    allowance = _money(r"testing allowance[^\d$]*(?:USD\s*)?\$?(\d+(?:\.\d+)?)", brief.text)
    estimated = calc_test_cost(arm_prices[:2], fees)
    available = round(request.budget_usd - rollout_usd, 2)
    max_test = min(available, allowance[0]) if allowance else available
    result = {"estimated_cost_usd": estimated, "available_for_test_usd": available, "fits_budget": estimated <= max_test}
    if request.decision_deadline:
        result["fits_deadline"] = fits_deadline(delivery_days, reporting_days, request.as_of, request.decision_deadline)
    return result
