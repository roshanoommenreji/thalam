# covers: SPEC-006-R2, SPEC-006-R6
"""The agent's code never mentions the seed user, the search admin key or a write call."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FORBIDDEN = ("SERVICENOW_SEED", "SERVICENOW_WRITE", "SEARCH_ADMIN_KEY")


def _sources() -> list[Path]:
    return [*(ROOT / "services" / "agent" / "thalam_agent").rglob("*.py"),
            *(ROOT / "services" / "gateway" / "thalam_gateway").rglob("*.py")]


def test_there_is_agent_code_to_check() -> None:
    assert len(_sources()) > 10


def test_no_agent_or_gateway_file_names_a_write_credential() -> None:
    hits = [f"{path.name}: {name}" for path in _sources()
            for name in FORBIDDEN if name in path.read_text(encoding="utf-8")]
    assert hits == []


def test_no_agent_or_gateway_file_makes_a_write_request() -> None:
    hits = [path.name for path in _sources()
            for text in [path.read_text(encoding="utf-8")]
            if any(word in text for word in ('method="PUT"', 'method="PATCH"',
                                             'method="DELETE"'))]
    assert hits == []


def test_the_only_post_is_the_knowledge_retrieve() -> None:
    posting = {path.name for path in _sources()
               if 'method="POST"' in path.read_text(encoding="utf-8")}
    assert posting <= {"knowledge.py"}
