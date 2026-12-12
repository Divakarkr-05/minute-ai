import sys
import types
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.cache import DiskCache
from agent.config import Settings
from agent.llm import LLM


class _Usage:
    prompt_token_count = 11
    candidates_token_count = 7
    total_token_count = 18


class _Response:
    text = '{"rationale":"mocked"}'
    usage_metadata = _Usage()


class _FunctionCall:
    name = "inspect_creative"
    args: ClassVar[dict[str, str]] = {"ad_id": "ad_1"}


class _Part:
    function_call = _FunctionCall()
    text = None


class _Candidate:
    content = types.SimpleNamespace(parts=[_Part()])


class _FunctionResponse:
    candidates: ClassVar[list[_Candidate]] = [_Candidate()]
    usage_metadata = _Usage()


class _Models:
    def __init__(self):
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return _Response()


def test_mocked_gemini_usage_and_tools(tmp_path, monkeypatch):
    models = _Models()
    google = types.ModuleType("google")
    genai = types.ModuleType("google.genai")
    genai.Client = lambda api_key: types.SimpleNamespace(models=models)
    genai_types = types.ModuleType("google.genai.types")
    genai_types.GenerateContentConfig = lambda **kwargs: kwargs
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", genai_types)
    settings = Settings(Path("."), Path("."), tmp_path / "traces", tmp_path / "cache", "gemini-test", "fake-key", 1, 2)
    trace = types.SimpleNamespace(events=[], add=lambda *args: None)
    result = LLM(settings, DiskCache(settings.cache_dir), trace).complete("system", "user", "case", tools=[{"function_declarations": []}])
    assert result == {"rationale": "mocked"}
    assert "tools" not in models.calls[0]["config"] or models.calls[0]["config"]["tools"] == [{"function_declarations": []}]
    assert models.calls[0]["config"]["response_mime_type"] == "application/json"
    assert "creative_recommendations_json" in models.calls[0]["config"]["response_schema"]["properties"]


def test_function_call_parts_are_preserved_without_text_warning(tmp_path, monkeypatch):
    models = _Models()
    models.generate_content = lambda **kwargs: _FunctionResponse()
    google = types.ModuleType("google")
    genai = types.ModuleType("google.genai")
    genai.Client = lambda api_key: types.SimpleNamespace(models=models)
    genai_types = types.ModuleType("google.genai.types")
    genai_types.GenerateContentConfig = lambda **kwargs: kwargs
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", genai_types)
    settings = Settings(Path("."), Path("."), tmp_path / "traces", tmp_path / "cache", "gemini-test", "fake-key", 1, 2)
    events = []
    trace = types.SimpleNamespace(events=events, add=lambda kind, payload: events.append((kind, payload)))
    result = LLM(settings, DiskCache(settings.cache_dir), trace).complete("system", "user", "case")
    assert result == {"_function_calls": [{"name": "inspect_creative", "args": {"ad_id": "ad_1"}}]}
    assert any(kind == "llm_function_call" for kind, _ in events)


def test_empty_cached_planner_response_is_bypassed(tmp_path, monkeypatch):
    models = _Models()
    google = types.ModuleType("google")
    genai = types.ModuleType("google.genai")
    genai.Client = lambda api_key: types.SimpleNamespace(models=models)
    genai_types = types.ModuleType("google.genai.types")
    genai_types.GenerateContentConfig = lambda **kwargs: kwargs
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", genai_types)
    settings = Settings(Path("."), Path("."), tmp_path / "traces", tmp_path / "cache", "gemini-test", "fake-key", 1, 2)
    trace = types.SimpleNamespace(events=[], add=lambda *args: None)
    llm = LLM(settings, DiskCache(settings.cache_dir), trace)
    key = __import__("json").dumps(["planner-response-v3", settings.model, "system", "user", None], sort_keys=True)
    llm.cache.put(key, {})
    assert llm.complete("system", "user", "case")["rationale"] == "mocked"
    assert len(models.calls) == 1
