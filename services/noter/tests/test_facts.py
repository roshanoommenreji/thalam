"""Facts: the Jira issues and merged pull requests a note may cite (SPEC-010-R1)."""
# covers: SPEC-010-R1

from __future__ import annotations

from collections.abc import Callable

import pytest
from noter_cases import Jira, item, pr, release
from sqlalchemy.orm import Session
from thalam_noter import facts as facts_module
from thalam_noter.facts import UnknownRelease, build_facts

Switch = Callable[[str | None], Session]


def _built(db: Session, jira: Jira | None = None) -> facts_module.FactSet:
    return build_facts(db.connection(), jira, "payments-gw", "3.2.1")


def test_jira_and_pull_requests_become_facts_with_ids(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding on refunds")
    item(db, rid, "FIN-412", "Add a retry", status="In Progress")
    pr(db, rid, "payments-gw#212", "Retry failed captures")
    got = _built(db, Jira(open_keys=["FIN-412"]))
    assert [f.id for f in got.facts] == ["jira:FIN-411", "jira:FIN-412", "pr:payments-gw#212"]
    assert [f.status for f in got.facts] == ["done", "open", "merged"]
    assert (got.jira, got.prs, got.release) == ("live", "seeded", "payments-gw 3.2.1")


def test_without_a_jira_client_the_stored_rows_are_used_and_say_so(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding", status="Done")
    item(db, rid, "FIN-412", "Add a retry", status="In Progress")
    got = _built(db, None)
    assert got.jira == "stored"
    assert [f.status for f in got.facts] == ["done", "open"]


def test_a_jira_that_is_down_falls_back_to_the_stored_rows(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding")
    got = _built(db, Jira(down=True))
    assert got.jira == "stored"
    assert got.facts[0].title == "Fix rounding"


def test_a_release_with_nothing_says_none_for_both_sources(db: Session) -> None:
    release(db)
    got = _built(db, Jira())
    assert (got.facts, got.jira, got.prs) == ((), "none", "none")


def test_titles_are_flattened_and_capped(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "line one\nline two\u200b " + "x" * 300)
    got = _built(db, None)
    title = got.facts[0].title
    assert "\n" not in title and "\u200b" not in title
    assert len(title) == 120


def test_the_internal_marker_is_noticed_and_removed_from_the_title(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "[internal] Rotate the signing key")
    pr(db, rid, "payments-gw#215", "Upgrade the client", internal=True)
    got = {f.id: f for f in _built(db, None).facts}
    assert got["jira:FIN-411"].internal and got["jira:FIN-411"].title == "Rotate the signing key"
    assert got["pr:payments-gw#215"].internal


def test_an_unknown_release_is_refused(db: Session) -> None:
    release(db)
    with pytest.raises(UnknownRelease):
        build_facts(db.connection(), None, "payments-gw", "9.9.9")


def test_the_noter_role_can_read_everything_the_facts_need(db: Session, as_role: Switch) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding")
    pr(db, rid, "payments-gw#212", "Retry failed captures")
    as_role("thalam_noter")
    assert len(_built(db, None).facts) == 2
    as_role(None)
