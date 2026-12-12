from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    dataset: Path
    trace_dir: Path
    cache_dir: Path
    model: str
    gemini_api_key: str | None
    input_price_per_million: float
    output_price_per_million: float

    @classmethod
    def from_root(cls, root: Path, model: str | None = None) -> Settings:
        load_dotenv(root / ".env", override=False)
        return cls(root, root / "dataset", root / "code" / "traces", root / "code" / ".cache", model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), os.getenv("GEMINI_API_KEY"), float(os.getenv("GEMINI_INPUT_PRICE_PER_MILLION", "0")), float(os.getenv("GEMINI_OUTPUT_PRICE_PER_MILLION", "0")))


DB_NAMES = ("case_scopes", "ads", "delivery_report", "outcome_reports", "secondary_reports", "ad_limits", "ab_tests", "video_segment_metrics")

# USD per one million tokens; zero is correct for deterministic/no-key runs.
MODEL_PRICING_USD_PER_MILLION = {"gemini-configured": {"input": 0.0, "output": 0.0}}
