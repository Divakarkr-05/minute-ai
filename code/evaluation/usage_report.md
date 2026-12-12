# Usage report

Output cases with traces: 500
Provider: Google Gemini through the official google-genai SDK; dry-run and missing-key runs use no model calls.
Model and VLM calls: aggregated from trace `llm_call` and `vlm_call` events for output case IDs only. API keys are never logged.
Successful model/VLM calls: 0
Model/VLM errors: 557
Input tokens: 0
Output tokens: 0
Total tokens: 0
Average tokens per request: 0.00
Estimated total cost USD: 0.000000
Estimated cost per request USD: 0.000000
Pricing: read from GEMINI_INPUT_PRICE_PER_MILLION and GEMINI_OUTPUT_PRICE_PER_MILLION; values are intentionally not hardcoded.
