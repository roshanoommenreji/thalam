"""An approved publish: the policy and the draft are checked again at the moment of writing, and
only the approved customer lines reach the Jira version (SPEC-023-R2, R3)."""
# covers: SPEC-023-R2, SPEC-023-R3

from __future__ import annotations

import json
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.request import Request

import pytest
from executor_world import Shop, graph_with
from sqlalchemy import text
from thalam_executor.jira_write import JiraPublisher
from thalam_executor.steps import Result, StepFailed
from thalam_shared import policy
from thalam_shared.proposals import STEP_PUBLISH, PublishNotes, notes_hash

LINES = ["Faster card capture.", "Fixes a retry bug."]
RECORD = PublishNotes("payments-gw", "3.3.0", 5, notes_hash(LINES))


class Jira:
    def __init__(self, versions: list[dict[str, object]]) -> None:
        self.versions = versions
        self.sent: list[tuple[str, str, object]] = []

    def __call__(self, request: Request) -> bytes:
        body = json.loads(request.data) if request.data else None  # type: ignore[arg-type]
        self.sent.append((request.get_method(), urlsplit(request.full_url).path, body))
        return json.dumps(self.versions).encode() if request.get_method() == "GET" else b"{}"


def _publisher(jira: Jira) -> JiraPublisher:
    return JiraPublisher("cloud", "bot@example.com", "tok", "SHOP", do=jira)


class Publisher:
    def __init__(self, fail: str | None = None) -> None:
        self.fail, self.asked, self.descriptions = fail, 0, []  # type: ignore[var-annotated]

    def ensure(self, record: PublishNotes, description: str) -> tuple[Result, str]:
        self.asked += 1
        self.descriptions.append(description)
        if self.fail:
            raise StepFailed(self.fail)
        return "done", "version 10001"


# --- the Jira write (R3) -----------------------------------------------------------------------

def test_the_notes_are_written_escaped_and_a_failure_is_recorded() -> None:
    jira = Jira([{"name": "payments-gw 3.3.0", "id": "10001", "description": "old"}])
    text_ = "Customer release notes\n- one"
    assert _publisher(jira).ensure(RECORD, text_) == ("done", "version 10001")
    method, path, body = jira.sent[-1]
    assert method == "PUT" and path.endswith("/version/10001") and body == {"description": text_}
    # the same text again changes nothing
    jira2 = Jira([{"name": "payments-gw 3.3.0", "id": "10001", "description": text_}])
    assert _publisher(jira2).ensure(RECORD, text_) == ("already_done", "notes already published")
    assert [m for m, _, _ in jira2.sent] == ["GET"]
    # a version Thalam never made is rejected, and an odd id is a bad reply
    with pytest.raises(StepFailed, match="rejected"):
        _publisher(Jira([])).ensure(RECORD, text_)
    with pytest.raises(StepFailed, match="bad_reply"):
        _publisher(Jira([{"name": "payments-gw 3.3.0", "id": "../x"}])).ensure(RECORD, text_)


# --- the executor pass (R2) --------------------------------------------------------------------

def _draft(shop: Shop, lines: list[str] = LINES, *, age: str = "5 minutes",
           drafted_by: str = "model", fallback: bool = False, version: str = "3.3.0") -> int:
    shop.as_role(None)
    shop.db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                         " VALUES ('payments-gw', 't', 'service', 'production', '')"
                         " ON CONFLICT (name) DO NOTHING"))
    shop.db.execute(text("INSERT INTO release (component_id, version) SELECT id, :v FROM component"
                         " WHERE name = 'payments-gw' ON CONFLICT DO NOTHING"), {"v": version})
    notes = shop.db.execute(text(
        "INSERT INTO release_notes (release_id, source_jira, source_prs, drafted_by, lines_total,"
        " lines_fallback, requested_by, at) SELECT r.id, 'stored', 'seeded', :by, :n, 0, 'roshan',"
        " now() - CAST(:age AS interval) FROM release r WHERE r.version = :v RETURNING id"),
        {"by": drafted_by, "n": len(lines), "age": age, "v": version}).scalar_one()
    for position, line in enumerate(lines):
        shop.db.execute(text("INSERT INTO release_note_line (notes_id, audience, position, text,"
                             " fallback) VALUES (:n, 'customer', :p, :t, :f)"),
                        {"n": notes, "p": position, "t": line, "f": fallback})
    return int(notes)


def _publish(shop: Shop, notes: int, hashed: str | None = None, decision: str = "approve") -> int:
    shop.as_role(None)
    number = shop.db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, notes_id, notes_hash, at) VALUES ('publish_notes',"
        " 'payments-gw', '3.3.0', 'publish_notes:payments-gw@3.3.0:notes' || CAST(:n AS text),"
        " 'roshan', 't1', 'ask', '', 'pending', :n, :h, now()) RETURNING id"),
        {"n": notes, "h": hashed or notes_hash(LINES)}).scalar_one()
    shop.db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                         " VALUES (:id, :v, 'priya', '')"), {"id": number, "v": decision})
    return int(number)


def _live(pass_of: Callable[..., list[str]], publisher: object, mode: str = "live") -> list[str]:
    return pass_of(writers={STEP_PUBLISH: publisher}, mode=mode, graph=graph_with("released"),
                   classify=policy.classify)


def test_an_approved_unchanged_fresh_draft_is_written_once(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _publish(shop, _draft(shop))
    publisher = Publisher()
    _live(pass_of, publisher)
    assert publisher.asked == 1 and shop.outcome(number) == "done"
    assert publisher.descriptions[0].split("\n")[1:] == ["- " + line for line in LINES]
    assert [(s, r) for s, r, _ in shop.steps(number)] == [(STEP_PUBLISH, "done")]
    _live(pass_of, publisher)  # a rerun finds the outcome and does nothing
    assert publisher.asked == 1


def test_a_changed_or_stale_draft_is_refused(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    changed = _publish(shop, _draft(shop, ["Faster card capture.", "SOMETHING ELSE"]))
    stale = _publish(shop, _draft(shop, LINES, age="90 minutes"))
    missing_lines = _publish(shop, _draft(shop, []), notes_hash([]))
    publisher = Publisher()
    report = _live(pass_of, publisher)
    assert publisher.asked == 0
    assert [shop.outcome(n) for n in (changed, stale, missing_lines)] == ["refused"] * 3
    assert any("draft_changed" in line for line in report)
    assert any("draft_stale" in line for line in report)
    assert any("no_customer_lines" in line for line in report)
    assert all(shop.steps(n) == [] for n in (changed, stale, missing_lines))


def test_a_draft_of_another_release_is_refused(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _publish(shop, _draft(shop, version="3.4.0"))
    publisher = Publisher()
    assert "other_release" in " ".join(_live(pass_of, publisher))
    assert publisher.asked == 0 and shop.outcome(number) == "refused"


def test_a_template_fallback_says_so_in_what_is_written(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    _publish(shop, _draft(shop, drafted_by="template", fallback=True))
    publisher = Publisher()
    _live(pass_of, publisher)
    assert "template wording" in publisher.descriptions[0]


def test_a_failed_write_is_recorded_and_the_outcome_waits_for_the_retry(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _publish(shop, _draft(shop))
    publisher = Publisher(fail="unreachable")
    assert "failed (unreachable)" in _live(pass_of, publisher)[0]
    assert shop.steps(number) == [(STEP_PUBLISH, "failed", "unreachable")]
    assert shop.outcome(number) is None
    publisher.fail = None
    shop.backdate_executions()
    _live(pass_of, publisher)
    assert shop.outcome(number) == "done"


def test_a_denied_publish_calls_nothing(shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _publish(shop, _draft(shop), decision="deny")
    publisher = Publisher()
    _live(pass_of, publisher)
    assert publisher.asked == 0 and shop.outcome(number) == "denied"


def test_dry_run_records_would_do_and_writes_nothing(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _publish(shop, _draft(shop))
    publisher = Publisher()
    _live(pass_of, publisher, mode="dry-run")
    _live(pass_of, publisher, mode="dry-run")
    assert publisher.asked == 0 and shop.outcome(number) is None
    assert [(s, r) for s, r, _ in shop.steps(number)] == [(STEP_PUBLISH, "would_do")]
