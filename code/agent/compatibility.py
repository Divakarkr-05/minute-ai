from __future__ import annotations

import re
from typing import Any


def scope_compatible(scope: dict[str, Any], delivery: dict[str, Any] | None, ad: dict[str, Any]) -> tuple[bool, list[str]]:
    """Require a served delivery in the exact target scope; never collapse look-alike markets."""
    reasons: list[str] = []
    if delivery is None:
        reasons.append("no delivery in exact scope")
    elif delivery.get("scope_id") != scope.get("scope_id"):
        reasons.append("delivery scope mismatch")
    copy = (ad.get("ad_copy") or "").lower()
    language = (scope.get("language") or "").lower()
    explicit = re.search(r"\b(?:lang(?:uage)?|locale)\s*[:=]\s*([a-z]{2}(?:-[a-z]{2})?)", copy)
    if explicit and not language.startswith(explicit.group(1).lower()):
        reasons.append("ad language marker differs from audience language")
    language_markers = {"es": ("spanish", "español"), "te": ("telugu",), "mr": ("marathi",), "fr": ("french", "français")}
    for code, markers in language_markers.items():
        if code in language and any(marker in copy for marker in markers):
            break
    return not reasons, reasons
