from __future__ import annotations

import json
import time
from typing import Any, ClassVar

from .cache import DiskCache
from .config import Settings


class LLM:
    """Small provider adapter; only this module knows the Gemini SDK."""

    def __init__(self, settings: Settings, cache: DiskCache, trace: Any):
        self.settings, self.cache, self.trace = settings, cache, trace
        self.calls: list[dict[str, Any]] = []

    RESPONSE_SCHEMA: ClassVar[dict[str, Any]] = {
        "type": "OBJECT",
        "properties": {
            "creative_recommendations_json": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"ad_variant_id": {"type": "STRING"}, "element": {"type": "STRING"}, "proposed_change": {"type": "STRING"}, "reason": {"type": "STRING"}, "source_id": {"type": "STRING"}}, "required": ["ad_variant_id", "proposed_change", "reason", "source_id"]}},
            "comparisons_json": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"status": {"type": "STRING"}, "comparison_id": {"type": "STRING"}, "finding": {"type": "STRING"}, "decision_rule": {"type": "STRING"}}, "required": ["status"]}},
            "rationale": {"type": "STRING", "minLength": 1},
        },
        "required": ["creative_recommendations_json", "comparisons_json", "rationale"],
    }

    @staticmethod
    def _response_json(response: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Read text and function-call parts without using the SDK's noisy .text shortcut.

        Gemini can return a candidate containing a function_call part.  In that
        case ``response.text`` may warn or raise because it is only a text
        convenience property.  The canonical SDK representation is the parts
        list, so parse that first and preserve tool calls for the caller.
        """
        texts: list[str] = []
        function_calls: list[dict[str, Any]] = []
        for candidate in getattr(response, "candidates", None) or []:
            content = getattr(candidate, "content", None)
            for part in getattr(content, "parts", None) or []:
                text = getattr(part, "text", None)
                if text:
                    texts.append(text)
                call = getattr(part, "function_call", None)
                if call is not None:
                    args = getattr(call, "args", None) or {}
                    function_calls.append({"name": getattr(call, "name", ""), "args": dict(args) if hasattr(args, "items") else args})
        if not texts and not function_calls:
            # Some test doubles and older SDK responses expose only .text.
            text = getattr(response, "text", None)
            if text:
                texts.append(text)
        parsed: dict[str, Any] = {}
        for text in texts:
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                cleaned = text.strip()
                if cleaned.startswith("```"):
                    cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
                try:
                    value = json.loads(cleaned)
                except json.JSONDecodeError:
                    continue
            if isinstance(value, dict):
                parsed.update(value)
        if function_calls:
            parsed["_function_calls"] = function_calls
        return parsed, function_calls

    @staticmethod
    def _meaningful(parsed: dict[str, Any]) -> bool:
        rationale = parsed.get("rationale")
        if isinstance(rationale, str) and rationale.strip():
            return True
        for key in ("creative_recommendations_json", "comparisons_json"):
            value = parsed.get(key)
            if isinstance(value, list) and any(isinstance(item, dict) and any(str(v).strip() for v in item.values()) for item in value):
                return True
        return bool(parsed.get("_function_calls"))

    def complete(self, system: str, user: str, case_id: str, tools: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
        if not self.settings.gemini_api_key:
            return None
        # Versioning the prompt/schema invalidates old empty planner entries.
        key = json.dumps(["planner-response-v3", self.settings.model, system, user, tools], sort_keys=True)
        cached = self.cache.get(key)
        if cached is not None:
            if isinstance(cached, dict) and cached:
                self.trace.add("llm_cache", {"provider": "google-genai", "model": self.settings.model})
                return cached
            self.trace.add("llm_cache_empty_bypass", {"provider": "google-genai", "model": self.settings.model})
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.settings.gemini_api_key)
            for attempt in range(3):
                try:
                    config = types.GenerateContentConfig(system_instruction=system, temperature=0, response_mime_type="application/json", response_schema=self.RESPONSE_SCHEMA, tools=tools or None)
                    response = client.models.generate_content(model=self.settings.model, contents=user, config=config)
                    parsed, function_calls = self._response_json(response)
                    if function_calls:
                        self.trace.add("llm_function_call", {"provider": "google-genai", "model": self.settings.model, "case_id": case_id, "count": len(function_calls), "names": [x["name"] for x in function_calls]})
                    if not self._meaningful(parsed) and attempt < 2:
                        self.trace.add("llm_empty_response", {"provider": "google-genai", "model": self.settings.model, "case_id": case_id, "attempt": attempt + 1})
                        time.sleep(2 ** attempt)
                        continue
                    usage = getattr(response, "usage_metadata", None)
                    input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
                    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
                    total_tokens = int(getattr(usage, "total_token_count", input_tokens + output_tokens) or (input_tokens + output_tokens)) if usage else input_tokens + output_tokens
                    cost_usd = input_tokens / 1_000_000 * self.settings.input_price_per_million + output_tokens / 1_000_000 * self.settings.output_price_per_million
                    event = {"provider": "google-genai", "model": self.settings.model, "case_id": case_id, "input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": total_tokens, "estimated_cost_usd": round(cost_usd, 8)}
                    self.calls.append(event)
                    self.trace.add("llm_call", event)
                    if self._meaningful(parsed):
                        self.cache.put(key, parsed)
                    return parsed
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
        except Exception as exc:  # noqa: BLE001 - SDK errors vary by transport and model
            self.trace.add("llm_error", {"provider": "google-genai", "model": self.settings.model, "error_type": type(exc).__name__})
            return None

    def observe_media(self, system: str, question: str, media_parts: list[Any], case_id: str, cache_key: str) -> dict[str, Any] | None:
        if not self.settings.gemini_api_key:
            return None
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.trace.add("vlm_cache", {"provider": "google-genai", "model": self.settings.model})
            return cached
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.settings.gemini_api_key)
            response = client.models.generate_content(model=self.settings.model, contents=[question, *media_parts], config=types.GenerateContentConfig(system_instruction=system, temperature=0, response_mime_type="application/json"))
            parsed, function_calls = self._response_json(response)
            if function_calls:
                self.trace.add("vlm_function_call", {"provider": "google-genai", "model": self.settings.model, "case_id": case_id, "count": len(function_calls), "names": [x["name"] for x in function_calls]})
            usage = getattr(response, "usage_metadata", None)
            input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
            output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
            total_tokens = int(getattr(usage, "total_token_count", input_tokens + output_tokens) or (input_tokens + output_tokens)) if usage else input_tokens + output_tokens
            cost_usd = input_tokens / 1_000_000 * self.settings.input_price_per_million + output_tokens / 1_000_000 * self.settings.output_price_per_million
            self.trace.add("vlm_call", {"provider": "google-genai", "model": self.settings.model, "case_id": case_id, "input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": total_tokens, "estimated_cost_usd": round(cost_usd, 8)})
            self.cache.put(cache_key, parsed)
            return parsed
        except Exception as exc:  # noqa: BLE001 - SDK errors vary by transport and model
            self.trace.add("vlm_error", {"provider": "google-genai", "model": self.settings.model, "error_type": type(exc).__name__})
            return None
