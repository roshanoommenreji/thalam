# covers: SPEC-023-R4
# covers: SPEC-006-R2, SPEC-006-R6, SPEC-007-R11, SPEC-008-R8, SPEC-008-R11, SPEC-009-R11,
# covers: SPEC-010-R10
"""The agent's code never mentions the seed user, the search admin key or a write call."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FORBIDDEN = ("SERVICENOW_SEED", "SERVICENOW_WRITE", "SEARCH_ADMIN_KEY",
             # SPEC-007-R11: the executor's credentials, switch and database roles
             "JIRA_WRITE", "EXECUTOR_MODE", "thalam_executor", "THALAM_EXECUTOR",
             "thalam_approver", "THALAM_APPROVER", "thalam_executor",
             # SPEC-008-R8, R11: the Slack tokens belong to the approver alone, and the gateway
             # (which now files proposals) is scanned for them and for the executor's keys too
             "SLACK_", "SERVICENOW_WRITE_USER", "SERVICENOW_WRITE_PASSWORD", "JIRA_WRITE_TOKEN",
             # SPEC-009-R11: the gate's role, its package and its two tables' write side
             "thalam_checker", "THALAM_CHECKER", "models.CheckRun", "models.CheckResult",
             "INSERT INTO check_", "insert(models.Check", "models.ReleaseEvidence",
             # SPEC-010-R10: the notes role, its package and its tables' write side
             "thalam_noter", "THALAM_NOTER", "models.ReleaseNote", "models.ReleaseFact",
             "INSERT INTO release_note", "INSERT INTO release_fact",
             # SPEC-023-R4: the publish write (the Jira description) and the text it writes belong
             # to the executor; the agent only files a proposal that names a draft
             "JiraPublisher", "notes_description", "jira_write", "/rest/api/3/version")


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


def test_the_only_posts_are_the_knowledge_retrieve_and_the_shield_check() -> None:
    # Both POSTs only ask a question and read the answer: the AI Search query (knowledge.py) and
    # the Content Safety classification (screen/shield.py, SPEC-024). Neither changes anything.
    posting = {path.name for path in _sources()
               if 'method="POST"' in path.read_text(encoding="utf-8")}
    assert posting <= {"knowledge.py", "shield.py"}


def test_the_shield_posts_to_one_classification_path_only() -> None:
    # covers: SPEC-024-R1
    text = next(p for p in _sources() if p.name == "shield.py").read_text(encoding="utf-8")
    assert text.count("API = ") == 1 and "text:shieldPrompt" in text
    assert "urlopen" in text and text.count("method=") == 1


def test_no_agent_or_gateway_file_imports_the_executor() -> None:
    """The executor is a separate process; the agent may not so much as import it (R11)."""
    hits = [path.name for path in _sources()
            for text in [path.read_text(encoding="utf-8")]
            if "thalam_executor" in text or "import executor" in text]
    assert hits == []


def test_the_agent_inserts_only_into_the_proposal_table() -> None:
    """The one new write the agent has is a proposal row. No other chain table is named."""
    hits = [f"{path.name}: {name}" for path in _sources()
            for name in ("models.Decision", "models.Execution", "models.Outcome")
            if name in path.read_text(encoding="utf-8")]
    assert hits == []


def test_the_agent_reads_the_two_check_tables_and_writes_neither() -> None:
    """SPEC-009-R11: `readiness.py` selects from check_run and check_result and does no more."""
    text = (ROOT / "services" / "agent" / "thalam_agent" / "readiness.py").read_text(
        encoding="utf-8")
    assert "FROM check_run" in text and "FROM check_result" in text
    for word in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert word not in text, word
