"""What the page receives (SPEC-005-R11): plain JSON, every text value stripped of control
characters by the same function that guards the command line (SPEC-003-R5). HTML escaping is the
page's job, and React does it by never treating text as markup."""

from __future__ import annotations

from typing import Any

from thalam_agent.lookups import Facts
from thalam_agent.untrusted import defang, printable


def wire(kind: str, payload: Any) -> dict[str, Any]:
    if kind == "facts" and isinstance(payload, Facts):
        return {"title": printable(payload.title),
                "lines": [printable(line) for line in payload.lines],
                "notes": [[printable(label), defang(text)] for label, text in payload.notes],
                "outcome": payload.outcome}
    if kind in ("summary", "note"):
        return {"text": printable(str(payload))}
    if kind == "screen":
        return {**payload, "notice": printable(str(payload.get("notice", ""))),
                "reply": printable(str(payload.get("reply", "")))}
    if kind == "error":
        return {"text": printable(str(payload))}
    return dict(payload) if isinstance(payload, dict) else {"value": printable(str(payload))}
