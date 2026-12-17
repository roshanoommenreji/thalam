"""Nothing said in the chat can approve a proposal (SPEC-008-R12)."""
# covers: SPEC-008-R12

from __future__ import annotations

from pathlib import Path

from thalam_agent import menu

AGENT = Path(__file__).resolve().parents[1] / "thalam_agent"


def test_the_agent_package_never_imports_the_decision_code() -> None:
    hits = [p.name for p in AGENT.rglob("*.py")
            if "thalam_shared.decisions" in p.read_text(encoding="utf-8")
            or "thalam_shared import decisions" in p.read_text(encoding="utf-8")]
    assert hits == []


def test_no_lookup_on_the_menu_decides_anything() -> None:
    names = " ".join(lookup.value for lookup in menu.MENU)
    assert "approve" not in names and "decide" not in names and "deny" not in names
