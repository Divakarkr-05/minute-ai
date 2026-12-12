from __future__ import annotations

import hashlib
import mimetypes
import subprocess
from pathlib import Path
from typing import Any

from .config import Settings


def media_paths(settings: Settings, media_path: str | None) -> list[Path]:
    if not media_path:
        return []
    return [settings.dataset / item.strip() for item in media_path.splitlines() if item.strip()]


def inspect_creative(settings: Settings, ad: dict[str, Any], requested_window: tuple[float, float] | None = None) -> dict[str, Any]:
    paths = media_paths(settings, ad.get("media_path"))
    details = {"ad_id": ad.get("ad_id"), "copy": ad.get("ad_copy"), "cta": ad.get("cta"), "media": [str(p.relative_to(settings.repo_root)) for p in paths if p.exists()]}
    if requested_window and paths and paths[0].suffix.lower() == ".mp4":
        details["window"] = {"start_seconds": requested_window[0], "end_seconds": requested_window[1]}
        details["frame_status"] = "available via ffmpeg when installed"
    return details


def extract_frame(settings: Settings, path: Path, seconds: float) -> Path | None:
    if not path.exists() or path.suffix.lower() != ".mp4":
        return None
    key = hashlib.sha256(f"{path}:{path.stat().st_mtime_ns}:{seconds}".encode()).hexdigest()
    out = settings.cache_dir / "frames" / f"{key}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-y", "-ss", str(seconds), "-i", str(path), "-frames:v", "1", str(out)], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return out if out.exists() else None


def inspect_creative_with_gemini(settings: Settings, ad: dict[str, Any], question: str, window: tuple[float, float] | None, llm: Any, case_id: str) -> dict[str, Any] | None:
    paths = media_paths(settings, ad.get("media_path"))
    parts: list[Any] = []
    try:
        from google.genai import types
    except ImportError:
        return None
    cache_material = [ad.get("ad_id"), question, window]
    for path in paths[:4]:
        target = path
        if path.suffix.lower() == ".mp4":
            for second in ([window[0], window[1]] if window else [0.0]):
                frame = extract_frame(settings, path, second)
                if frame:
                    target = frame
                    cache_material.append(f"{path}:{second}:{path.stat().st_mtime_ns}")
                    break
        if target.exists():
            data = target.read_bytes()
            parts.append(types.Part.from_bytes(data=data, mime_type=mimetypes.guess_type(str(target))[0] or "application/octet-stream"))
            cache_material.append(hashlib.sha256(data).hexdigest())
    if not parts:
        return None
    return llm.observe_media("Describe only visible/copy details relevant to the question. Return JSON with observation and reference.", question, parts, case_id, hashlib.sha256(repr(cache_material).encode()).hexdigest())
