"""The approver opens no port, holds no write key; no one else holds its tokens (SPEC-008-R8)."""
# covers: SPEC-008-R8

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
APPROVER = ROOT / "services" / "approver" / "thalam_approver"
OTHERS = [ROOT / "services" / name for name in ("agent", "gateway", "executor", "collector")]

# What the approver must never name: write credentials, the model, or the executor.
FORBIDDEN_IN_APPROVER = ("JIRA_WRITE", "SERVICENOW_WRITE", "SERVICENOW_SEED", "EXECUTOR_MODE",
                         "thalam_executor", "THALAM_EXECUTOR", "ANTHROPIC", "FOUNDRY",
                         "SEARCH_ADMIN_KEY", "thalam_agent", "THALAM_AGENT", "langgraph",
                         "langchain")
# What nobody but the approver may name.
SLACK_TOKENS = ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN")
# Anything that would open a listening port.
SERVER_WORDS = re.compile(r"\b(uvicorn|FastAPI|HTTPServer|socketserver|\.listen\(|\.bind\()")


def _py(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*.py") if "tests" not in p.parts]


def test_there_is_approver_code_to_check() -> None:
    assert len(_py(APPROVER)) >= 8


def test_the_approver_names_no_write_key_model_or_executor() -> None:
    hits = [f"{p.name}: {word}" for p in _py(APPROVER) for word in FORBIDDEN_IN_APPROVER
            if word in p.read_text(encoding="utf-8")]
    assert hits == []


def test_the_approver_opens_no_listening_port() -> None:
    hits = [p.name for p in _py(APPROVER) if SERVER_WORDS.search(p.read_text(encoding="utf-8"))]
    assert hits == []


def test_no_other_service_names_a_slack_token() -> None:
    hits = [f"{p.name}: {word}" for folder in OTHERS for p in _py(folder)
            for word in SLACK_TOKENS if word in p.read_text(encoding="utf-8")]
    assert hits == []


def test_the_approver_imports_nothing_from_the_executor_or_the_agent() -> None:
    hits = [p.name for p in _py(APPROVER)
            if re.search(r"^\s*(from|import)\s+thalam_(executor|agent|gateway|collector)",
                         p.read_text(encoding="utf-8"), re.M)]
    assert hits == []
