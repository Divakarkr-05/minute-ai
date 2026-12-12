from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from dataclasses import replace
from pathlib import Path

from agent.cache import DiskCache
from agent.config import Settings
from agent.llm import LLM
from agent.planner import plan_case
from agent.retrieval import load_requests
from agent.tracing import Trace
from agent.verifier import safe_plan, verify
from agent.writer import row, write_output


def run_case(settings: Settings, request, dry_run: bool) -> dict[str, str]:
    trace = Trace(settings.trace_dir / f"{request.case_id}.jsonl", request.case_id)
    trace.add("request", request.model_dump())
    llm = None if dry_run else LLM(settings, DiskCache(settings.cache_dir / "llm"), trace)
    try:
        plan, packet = plan_case(settings, request, llm)
        trace.add("retrieval", {"scopes": len(packet["scopes"]), "performance": len(packet["performance"]), "comparisons": len(packet["comparisons"])})
        violations = verify(request, plan, packet)
        trace.add("verification", {"violations": violations})
        if violations:
            plan = safe_plan(request)
        trace.add("plan", plan.model_dump())
        trace.write()
        return row(request, plan)
    except Exception as exc:  # noqa: BLE001 - one malformed case must not stop the run
        trace.add("error", {"type": type(exc).__name__, "message": str(exc)[:300]})
        plan = safe_plan(request)
        trace.add("plan", plan.model_dump()); trace.write()
        return row(request, plan)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--case")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--out", type=Path, default=Path("output.csv"))
    parser.add_argument("--model")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--trace-dir", type=Path, help="override trace directory for an isolated run")
    parser.add_argument("--cache-dir", type=Path, help="override cache directory for an isolated run")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    settings = Settings.from_root(root, args.model)
    if args.trace_dir:
        settings = replace(settings, trace_dir=args.trace_dir if args.trace_dir.is_absolute() else root / args.trace_dir)
    if args.cache_dir:
        settings = replace(settings, cache_dir=args.cache_dir if args.cache_dir.is_absolute() else root / args.cache_dir)
    requests = load_requests(settings, args.requests)
    if args.case: requests = [r for r in requests if r.case_id == args.case]
    if args.limit: requests = requests[:args.limit]
    if args.resume: requests = [r for r in requests if not (settings.trace_dir / f"{r.case_id}.jsonl").exists()]
    if args.workers > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = list(pool.map(lambda r: run_case(settings, r, args.dry_run), requests))
    else:
        rows = [run_case(settings, request, args.dry_run) for request in requests]
    rows.sort(key=lambda r: r["case_id"])
    write_output((root / args.out) if not args.out.is_absolute() else args.out, rows)
    print(json.dumps({"rows": len(rows), "out": str(args.out), "dry_run": args.dry_run}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
