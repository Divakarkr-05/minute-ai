# Phase 2 implementation report

## Completed changes

- Fixed missing-cap semantics: `None` is unlimited, zero is a real cap, scope/ad/capacity limits are combined, and `remaining_capacity` is converted using observed USD per confirmed outcome. The inference is documented in `NOTES.md`.
- Replaced global-max net value with per-ad signed contribution parsing and preserved negative values.
- Rewrote `evaluation/checks.py` to use direct SQLite queries and independent arithmetic. It validates budget, eligibility, caps, cutoff, pending status, secondary limits, under-allocation, and cited IDs.
- Added pooled A/B arm analysis with primary/secondary counts, rates, statuses, spend, limits, source IDs, and isolated/full-ad classification.
- Added generic test-price, fee, testing-allowance, available-budget, and deadline calculations.
- Corrected pending semantics so later-reported rows are invisible and only visible null-count records with future settlement are pending.
- Added exact-scope and explicit language-marker compatibility checks.
- Fixed nullable creative copy handling and added exact-copy reference validation.
- Added Gemini structured drafting with tool declarations, usage/cost telemetry, retries, cache support, and multimodal image/frame part construction. Deterministic arithmetic and verification remain authoritative.

## Validation

- Pytest: 12 passed.
- Ruff: passed.
- 37-sample dry-run: 35 PASS, 2 WARN, 0 FAIL.
- Sample scorecard: 57 allocation-pair overlaps, 35/37 exact unallocated-budget matches, 36/37 comparison-ID matches.
- WARN cases: `case_13` has no settled eligible limit-passing funding option; `case_34` has zero budget. Both are justified conservative outcomes.
- The 500-case job was not run in Phase 2, as required.

## Remaining limitations

- No live Gemini key was available in this workspace, so the SDK, tool declaration, usage, retry, and multimodal paths were tested with mocks rather than a network call.
- Gemini function-call result dispatch and repair-turn orchestration remain bounded rather than fully conversational; deterministic retrieval and validation still decide the final numbers.
- The existing root `output.csv` and reports are from the earlier full run; they were not regenerated after Phase 2 because the 500-case run was explicitly prohibited.

## Commands for the real terminal

```text
python3 -m pip install -r code/requirements.txt
python3 code/main.py --requests dataset/sample_marketing_requests.csv --limit 3 --workers 3
python3 code/main.py --requests dataset/sample_marketing_requests.csv --workers 8 --resume
python3 code/evaluation/main.py --requests dataset/sample_marketing_requests.csv --output output.csv
python3 code/main.py --workers 8 --resume
python3 code/evaluation/main.py --output output.csv
```

Set `GEMINI_API_KEY` and optionally `GEMINI_MODEL`, `GEMINI_INPUT_PRICE_PER_MILLION`, and `GEMINI_OUTPUT_PRICE_PER_MILLION` in an untracked `.env` before the first command.
