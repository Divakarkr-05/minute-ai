from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class Trace:
    def __init__(self, path: Path, case_id: str):
        self.path = path
        self.case_id = case_id
        self.events: list[dict[str, Any]] = []

    def add(self, kind: str, payload: Any) -> None:
        self.events.append({"ts": datetime.now(UTC).isoformat(), "case_id": self.case_id, "kind": kind, "payload": payload})

    def write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in self.events) + "\n", encoding="utf-8")
