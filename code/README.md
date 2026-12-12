# Campaign planner

Run from the repository root. Gemini credentials are loaded from `GEMINI_API_KEY` via `python-dotenv`; put local values in an untracked `.env` file or export them in the environment.

```text
python3 code/main.py
```

For a no-key smoke test use `python3 code/main.py --dry-run --limit 5`. The pipeline reads only `dataset/`, writes `output.csv`, stores per-case JSONL traces under `code/traces/`, and can optionally call Gemini through the official `google-genai` SDK for bounded structured planning and multimodal creative interpretation. Deterministic retrieval, metric calculation, validation, safe fallback, and output writing remain authoritative. Use `--resume` to skip traced cases and `--workers N` for concurrent cases.

The evaluator is run with `python3 code/evaluation/main.py --output output.csv`; it recomputes allocation, evidence, cutoff, and metric checks and writes the two required evaluation reports. Model and configurable input/output prices use `GEMINI_MODEL`, `GEMINI_INPUT_PRICE_PER_MILLION`, and `GEMINI_OUTPUT_PRICE_PER_MILLION`. API keys are never placed in traces, reports, or ZIPs.

## Phase 2 status

The Phase 2 implementation adds missing-cap semantics, signed per-ad net value, an independent SQLite evaluator, pooled A/B arm analysis, test-budget/deadline fields, stricter pending handling, compatibility/reference checks, null-copy safety, Gemini tool declarations, and multimodal image/frame request construction. The final 500-case job was intentionally not rerun during Phase 2; the supplied root `output.csv` remains the earlier verified run.

Real Gemini validation commands, after installing dependencies and placing `GEMINI_API_KEY` in an untracked root `.env`:

```text
python3 -m pip install -r code/requirements.txt
python3 code/main.py --requests dataset/sample_marketing_requests.csv --limit 3 --workers 3
python3 code/main.py --requests dataset/sample_marketing_requests.csv --workers 8 --resume
python3 code/evaluation/main.py --requests dataset/sample_marketing_requests.csv --output output.csv
python3 code/main.py --workers 8 --resume
python3 code/evaluation/main.py --output output.csv
```

The last two commands are the all-500 run and were not executed in Phase 2.

Gemini response handling parses candidate parts directly. Planning calls do not advertise an undispatched tool, while image/video inspection sends media parts through a separate VLM call. Traces distinguish `llm_call`, `vlm_call`, `llm_applied`, `llm_ignored`, and function-call events; arithmetic and constraint validation never come from model text.

The planner cache key is versioned (`planner-response-v3`) and empty cached objects are bypassed rather than reused. The fresh three-request validation command is:

```text
python3 code/main.py --requests dataset/sample_marketing_requests.csv --limit 3 --workers 1 --out tmp_real_v3.csv
```

Inspect `code/traces/case_01.jsonl` through `case_03.jsonl` for `llm_call` followed by `llm_applied`; delete the temporary CSV after review. This command was not run live in the current workspace because no `GEMINI_API_KEY` is available here.
