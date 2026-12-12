import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.metrics import (
    calc_test_cost,
    cost_per_outcome,
    fits_deadline,
    meets_limit,
    pooled_rate,
    rate,
    signed_net_value,
    spend_ceiling,
)
from agent.models import Brief, Request
from agent.test_planning import plan_test


def test_cost_and_zero():
    assert cost_per_outcome(20, 4)["value"] == 5
    assert cost_per_outcome(20, 0)["status"] == "unavailable"


def test_pooled_rate_is_weighted():
    n, d = pooled_rate([(1, 10), (9, 90)])
    assert rate(n, d, "x")["value"] == 10


def test_limit_operators():
    assert meets_limit(8, "confirmed", "<=", 8) is True
    assert meets_limit(8, "confirmed", "<", 8) is False
    assert meets_limit(8, "pending", "<=", 8) is None


def test_test_cost_and_deadline():
    assert calc_test_cost([10, 12], [3]) == 25
    assert fits_deadline(2, 3, "2026-01-01", "2026-01-07") is True


def test_cap_semantics():
    assert spend_ceiling(100) == 100
    assert spend_ceiling(100, scope_cap=50) == 50
    assert spend_ceiling(100, ad_cap=40) == 40
    assert spend_ceiling(100, remaining_capacity=5, observed_cost_per_unit=6) == 30
    assert spend_ceiling(100, scope_cap=50, ad_cap=40, remaining_capacity=5, observed_cost_per_unit=6) == 30
    assert spend_ceiling(100, ad_cap=0) == 0


def test_signed_net_value_preserves_sign():
    assert signed_net_value(10, 20, 5) == 30
    assert signed_net_value(10, 20, -5) == -70


def test_future_report_is_not_pending_or_visible():
    from agent.ab_analysis import _latest

    class Row(dict):
        __getattr__ = dict.get

    row = Row(report_id="r1", reported_on="2026-01-02", settles_on=None, count=4)
    chosen, pending = _latest([row], "2026-01-01", "count")
    assert chosen is None and pending is False


def test_null_copy_is_safe_and_reference_is_exact():
    from agent.compatibility import scope_compatible

    assert scope_compatible({"scope_id": "s1", "language": "en-US"}, {"scope_id": "s1"}, {"ad_copy": None})[0] is True
    assert scope_compatible({"scope_id": "s1", "language": "en-US"}, {"scope_id": "s1"}, {"ad_copy": "locale: es"})[0] is False


def test_test_planning_cost_and_allowance():
    request = Request(case_id="x", campaign_id="c", question="Run two arms at $25 of media for each arm with a one-time fee $5.", as_of="2026-01-01", decision_deadline="2026-01-04", budget_usd=100, objective="cost_per_outcome", success_event="x", secondary_metric="y", secondary_operator="<=", secondary_limit_pct=10)
    brief = Brief(campaign_id="c", text="Testing allowance Up to USD 40.")
    result = plan_test(request, brief, 20)
    assert result["estimated_cost_usd"] == 55
    assert result["available_for_test_usd"] == 80
    assert result["fits_budget"] is False
