from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import Settings
from agent.retrieval import load_requests

from evaluation.checks import check_row, read_output
from evaluation.judge import judge_claims


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--output", type=Path, default=Path("output.csv")); parser.add_argument("--requests", type=Path); parser.add_argument("--trace-dir", type=Path, help="trace directory belonging to this run"); args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]; settings = Settings.from_root(root)
    rows = read_output((root / args.output) if not args.output.is_absolute() else args.output)
    requests = load_requests(settings, args.requests)
    request_ids = {r.case_id for r in requests}; row_ids = {r["case_id"] for r in rows}
    results = []
    for request in requests:
        matches = [row for row in rows if row.get("case_id") == request.case_id]
        violations = ["missing output row"] if len(matches) != 1 else check_row(settings, matches[0], request)
        verdict, reason = judge_claims({"violations": violations, "allocations": json.loads(matches[0]["allocations_json"]) if matches and not violations else []})
        results.append((request.case_id, verdict, reason, violations))
    counts = {v: sum(1 for _, verdict, _, _ in results if verdict == v) for v in ("PASS", "WARN", "FAIL")}
    report = ["# Evaluation", "", f"Cases: {len(results)}", f"PASS: {counts['PASS']}  WARN: {counts['WARN']}  FAIL: {counts['FAIL']}", ""]
    if args.requests and args.requests.name == "sample_marketing_requests.csv":
        sample_path = root / "dataset" / "sample_output.csv"
        if sample_path.exists():
            with sample_path.open(encoding="utf-8", newline="") as handle: expected = {row["case_id"]: row for row in csv.DictReader(handle)}
            overlap = 0; unallocated_match = 0; comparison_match = 0
            for row in rows:
                if row["case_id"] not in expected: continue
                actual_alloc = {(a.get("ad_variant_id"), a.get("scope", {}).get("scope_id")) for a in json.loads(row["allocations_json"])}
                expected_alloc = {(a.get("ad_variant_id"), a.get("scope", {}).get("scope_id")) for a in json.loads(expected[row["case_id"]]["allocations_json"])}
                overlap += len(actual_alloc & expected_alloc)
                unallocated_match += float(row["unallocated_budget_usd"]) == float(expected[row["case_id"]]["unallocated_budget_usd"])
                actual_cmp = {c.get("comparison_id") for c in json.loads(row["comparisons_json"]) if c.get("comparison_id")}
                expected_cmp = {c.get("comparison_id") for c in json.loads(expected[row["case_id"]]["comparisons_json"]) if c.get("comparison_id")}
                comparison_match += bool(actual_cmp & expected_cmp) if expected_cmp else not actual_cmp
            report.extend(["## Sample scorecard", f"Allocation-overlap records: {overlap}", f"Unallocated-budget matches: {unallocated_match}/{len(rows)}", f"Comparison-ID matches: {comparison_match}/{len(rows)}", ""])
            print(json.dumps({"sample_allocation_overlap": overlap, "sample_unallocated_matches": unallocated_match, "sample_comparison_matches": comparison_match}))
    for case_id, verdict, reason, violations in results:
        report.append(f"## {case_id}: {verdict}")
        report.append(reason)
        if violations: report.append("Violations: " + "; ".join(violations))
        report.append("")
    (root / "code" / "evaluation" / "evaluation.md").write_text("\n".join(report), encoding="utf-8")
    # Scope usage to the cases actually present in the submitted output. This
    # prevents stale traces from older runs, skipped --resume cases, or other
    # request files from contaminating the report for this run.
    trace_root = args.trace_dir if args.trace_dir and args.trace_dir.is_absolute() else root / args.trace_dir if args.trace_dir else root / "code" / "traces"
    traces = [trace_root / f"{case_id}.jsonl" for case_id in sorted(row_ids) if (trace_root / f"{case_id}.jsonl").exists()]
    usage = ["# Usage report", "", f"Output cases with traces: {len(traces)}", "Provider: Google Gemini through the official google-genai SDK; dry-run and missing-key runs use no model calls.", "Model and VLM calls: aggregated from trace `llm_call` and `vlm_call` events for output case IDs only. API keys are never logged."]
    calls = []
    errors = []
    for trace in traces:
        for line in trace.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
                if event.get("kind") in {"llm_call", "vlm_call"}:
                    payload = dict(event["payload"])
                    payload["call_kind"] = event["kind"]
                    calls.append(payload)
                elif event.get("kind") in {"llm_error", "vlm_error"}:
                    errors.append(event)
            except json.JSONDecodeError: pass
    input_tokens = sum(int(c.get("input_tokens", 0)) for c in calls); output_tokens = sum(int(c.get("output_tokens", 0)) for c in calls); total_tokens = sum(int(c.get("total_tokens", int(c.get("input_tokens", 0)) + int(c.get("output_tokens", 0)))) for c in calls)
    by_model = {}
    for call in calls:
        model = call.get("model", "unknown"); kind = call.get("call_kind", "llm_call"); by_model.setdefault(model, {"calls": 0, "vlm_calls": 0, "input": 0, "output": 0, "total": 0}); by_model[model]["calls"] += 1; by_model[model]["vlm_calls"] += kind == "vlm_call"; by_model[model]["input"] += int(call.get("input_tokens", 0)); by_model[model]["output"] += int(call.get("output_tokens", 0)); by_model[model]["total"] += int(call.get("total_tokens", 0))
    total_cost = sum(float(c.get("estimated_cost_usd", 0.0)) for c in calls)
    usage.extend([f"Successful model/VLM calls: {len(calls)}", f"Model/VLM errors: {len(errors)}", f"Input tokens: {input_tokens}", f"Output tokens: {output_tokens}", f"Total tokens: {total_tokens}", f"Average tokens per request: {total_tokens / max(len(requests), 1):.2f}", f"Estimated total cost USD: {total_cost:.6f}", f"Estimated cost per request USD: {total_cost / max(len(requests), 1):.6f}", "Pricing: read from GEMINI_INPUT_PRICE_PER_MILLION and GEMINI_OUTPUT_PRICE_PER_MILLION; values are intentionally not hardcoded."])
    for model, values in by_model.items(): usage.append(f"{model}: calls={values['calls']}, vlm_calls={values['vlm_calls']}, input={values['input']}, output={values['output']}, total={values['total']}")
    (root / "code" / "evaluation" / "usage_report.md").write_text("\n".join(usage) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(results), "rows": len(rows), "missing": len(request_ids - row_ids), "extra": len(row_ids - request_ids), **counts}))
    return 0 if counts["FAIL"] == 0 and len(rows) == len(requests) else 1


if __name__ == "__main__": raise SystemExit(main())
