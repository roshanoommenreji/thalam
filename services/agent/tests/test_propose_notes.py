# covers: SPEC-023-R1
"""The chat files a publish-notes proposal from the latest stored draft, and publishes nothing
(SPEC-023-R1). The draft's number comes from the database, never from the question or the model."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from thalam_agent.lookups import Facts, run
from thalam_agent.menu import (
    MENU,
    NEEDS_RELEASE,
    PROPOSALS,
    RULE_ONLY,
    Lookup,
    Pick,
)
from thalam_agent.notes import LatestNotes, NotesUnavailable, StoredLine
from thalam_agent.proposals import Filed
from thalam_shared.graph import Component, Release, make_graph
from thalam_shared.outcomes import notice, words_for
from thalam_shared.policy import Verdict
from thalam_shared.proposals import KIND_PUBLISH, STEP_PUBLISH, PublishNotes, notes_hash

TODAY = date(2026, 12, 11)
ASK = Verdict(klass="ask", reason="")
GRAPH = make_graph([Component("payments-gw", "team-a")], [],
                   [Release("payments-gw", "3.3.0", "ready",
                            (date(2026, 12, 15), date(2026, 12, 15)))], [])


def _latest(stale: bool = False, customer: int = 2) -> LatestNotes:
    line = StoredLine("Faster card capture.", ("jira:PAY-1",), False)
    return LatestNotes(7, 5, stale, "model", "stored", "seeded", 3, 0,
                       {"engineering": (line,), "customer": (line,) * customer, "cab": (line,)})


@dataclass
class Notes:
    answer: LatestNotes | None | Exception = None
    max_age_minutes: int = 60
    asked: list[tuple[str, str]] = field(default_factory=list)

    def latest(self, component: str, version: str) -> LatestNotes | None:
        self.asked.append((component, version))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@dataclass
class Sink:
    filed: list[tuple[object, Verdict]] = field(default_factory=list)

    def file(self, record: object, verdict: Verdict, filed_by: str, thread: str) -> Filed:
        self.filed.append((record, verdict))
        return Filed(len(self.filed), existing=False, refused=verdict.klass == "never")


def ask(notes: Notes | None, sink: Sink | None, *, version: str = "3.3.0",
        question: str = "publish the notes for payments-gw 3.3.0",
        classify: Callable[..., Verdict] = lambda *a, **k: ASK) -> Facts:
    return run(Pick(lookup=Lookup.PROPOSE_PUBLISH_NOTES, component="payments-gw", version=version),
               GRAPH, question, TODAY, lambda c, v: [], None,  # type: ignore[arg-type]
               proposals=sink, actor=("roshan", "t1"), classify=classify, notes=notes)


def test_the_chat_files_a_publish_proposal_and_publishes_nothing() -> None:
    seen: list[str] = []

    def classify(step: str, *args: object, **kwargs: object) -> Verdict:
        seen.append(step)
        return ASK

    sink = Sink()
    facts = ask(Notes(_latest()), sink, classify=classify)
    assert sink.filed == [(PublishNotes("payments-gw", "3.3.0", 7,
                                        notes_hash(["Faster card capture."] * 2)), ASK)]
    assert seen == [STEP_PUBLISH]
    assert facts.proposal == 1 and facts.outcome == "answered"
    assert "draft 7" in facts.lines[0] and "nothing has been published" in " ".join(facts.lines)


def test_it_is_rule_chosen_says_it_publishes_nothing_and_needs_the_release_spelled_out() -> None:
    assert Lookup.PROPOSE_PUBLISH_NOTES in PROPOSALS | NEEDS_RELEASE
    assert "publishes nothing" in RULE_ONLY[Lookup.PROPOSE_PUBLISH_NOTES]
    assert Lookup.PROPOSE_PUBLISH_NOTES not in MENU


def test_no_draft_a_stale_draft_or_no_customer_line_files_nothing() -> None:
    for notes, word in ((Notes(None), "make notes"), (Notes(_latest(stale=True)), "older than"),
                        (Notes(_latest(customer=0)), "customer")):
        sink = Sink()
        facts = ask(notes, sink)
        assert sink.filed == [] and facts.outcome == "refused" and facts.proposal == 0
        assert word in " ".join(facts.lines)


def test_unreadable_drafts_or_no_sink_or_no_source_file_nothing() -> None:
    sink = Sink()
    assert ask(Notes(NotesUnavailable()), sink).outcome == "unavailable"
    assert ask(Notes(_latest()), None).outcome == "refused"
    assert ask(None, sink).outcome == "refused"
    assert sink.filed == []


def test_an_unknown_release_is_refused_before_the_draft_is_read() -> None:
    notes = Notes(_latest())
    assert ask(notes, Sink(), version="9.9.9").outcome == "refused"
    assert notes.asked == []


def test_a_policy_refusal_is_reported_and_does_not_pause_the_chat() -> None:
    never = Verdict(klass="never", reason="unknown")
    facts = ask(Notes(_latest()), Sink(), classify=lambda *a, **k: never)
    assert facts.outcome == "refused" and facts.proposal == 0
    assert "cannot be approved" in " ".join(facts.lines)


def test_the_resume_notice_says_what_happened_in_publish_words() -> None:
    assert "written to the Jira version" in notice("done", "payments-gw", "3.3.0", 4, KIND_PUBLISH)
    assert "nothing was published" in notice("denied", "payments-gw", "3.3.0", 4, KIND_PUBLISH)
    assert set(words_for(KIND_PUBLISH)) == {"done", "denied", "expired", "partial", "failed",
                                            "refused"}
