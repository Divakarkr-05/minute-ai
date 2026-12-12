import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import Settings
from agent.models import Request
from evaluation.checks import check_row


def _request(settings: Settings) -> Request:
    with (settings.dataset / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
        return Request.model_validate(next(csv.DictReader(handle)))


def _row(**overrides):
    row = {"case_id": "case_36", "allocations_json": "[]", "unallocated_budget_usd": "125", "decision_metrics_json": "[]", "creative_recommendations_json": "[]", "comparisons_json": "[]", "evidence_refs_json": "[]", "rationale": "hold"}
    row.update(overrides)
    return row


def test_independent_evaluator_rejects_over_budget():
    settings = Settings.from_root(Path(__file__).resolve().parents[2])
    request = _request(settings)
    row = _row(case_id=request.case_id, unallocated_budget_usd="0", allocations_json='[{"ad_variant_id":"ad_09","scope":{"scope_id":"scope_1379"},"allocation_usd":999}]')
    assert any("budget" in item for item in check_row(settings, row, request))


def test_independent_evaluator_rejects_ineligible_scope():
    settings = Settings.from_root(Path(__file__).resolve().parents[2])
    request = _request(settings)
    row = _row(case_id=request.case_id, unallocated_budget_usd="0", allocations_json='[{"ad_variant_id":"ad_09","scope":{"scope_id":"scope_01"},"allocation_usd":1}]')
    assert any("scope" in item or "unknown" in item for item in check_row(settings, row, request))
