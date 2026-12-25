"""The read-only lookups and what gets printed (SPEC-003-R4, R5, R6).

`Facts.lines` are made by code from validated names, versions, states and dates. `Facts.notes` hold
text people wrote; it goes to the model as data and is never printed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from thalam_shared import ask as graph_cli
from thalam_shared import digest, policy
from thalam_shared.dora import render as render_dora
from thalam_shared.graph import Graph, UnknownName, in_freeze, release
from thalam_shared.policy import CheckInput, Verdict
from thalam_shared.proposals import (
    STEP_GO,
    STEP_PUBLISH,
    STEPS,
    GoNoGo,
    PublishNotes,
    ReleaseRecords,
    notes_hash,
)

from thalam_agent import notes as notes_store
from thalam_agent import readiness as readiness_store
from thalam_agent import watches as watch_store
from thalam_agent.dates import find_range
from thalam_agent.dora import DoraSource, DoraUnavailable
from thalam_agent.jira import JiraSource, JiraUnavailable
from thalam_agent.knowledge import KnowledgeSource, KnowledgeUnavailable
from thalam_agent.menu import MENU, NEEDS_RELEASE, RULE_ONLY, Lookup, Pick
from thalam_agent.notes import NotesSource, NotesUnavailable
from thalam_agent.proposals import Filed, ProposalSink
from thalam_agent.readiness import ReadinessSource, ReadinessUnavailable
from thalam_agent.servicenow import ChangeSource, ChangeUnavailable
from thalam_agent.untrusted import flatten, printable
from thalam_agent.watches import WatchSource, WatchUnavailable

_STATUS = re.compile(r"[A-Za-z][A-Za-z ]{0,39}")
_WHEN = re.compile(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?")
# What the graph calls a release whose change was approved, or has moved on from approval.
_APPROVED_IN_GRAPH = frozenset({"change_approved", "deploying", "verifying", "released",
                                "rolled_back"})
KeysOf = Callable[[str, str], list[str]]


@dataclass(frozen=True)
class Facts:
    title: str
    lines: tuple[str, ...]
    notes: tuple[tuple[str, str], ...] = ()
    outcome: str = "answered"  # answered | refused | unavailable
    # How many of the last `lines` are quotes from a document. They are printed, but never sent to
    # the model as FACTS: the model reads that text only inside the labelled data block (rule 4).
    quoted: int = 0
    # The proposal number when THIS call filed a new one that was not refused: the chat then pauses
    # until a person decides (SPEC-008-R9). Zero for every other answer.
    proposal: int = 0


def render(facts: Facts) -> str:
    rows = [f"Facts: {facts.title}"] + [f"  {line}" for line in facts.lines]
    return "\n".join(printable(row) for row in rows)


def _refused(title: str, *lines: str) -> Facts:
    return Facts(title, lines, outcome="refused")


def _from_graph(g: Graph, title: str, words: list[str]) -> Facts:
    """The Phase 1 answer, the same one `make ask` prints."""
    code, lines = graph_cli.answer(g, words)
    if code == graph_cli.BAD_INPUT:
        return _refused(title, *lines)
    if code == graph_cli.ANSWERED and words[0] != "before":
        # Those lists start with their own heading, which the title already says.
        lines = [line.removeprefix("  ") for line in lines[1:]]
    return Facts(title, tuple(lines))


def _day(start: date, end: date) -> str:
    return start.isoformat() if start == end else f"{start.isoformat()} to {end.isoformat()}"


def _releases(g: Graph, component: str, period: tuple[date, date] | None) -> Facts:
    rows = [r for r in g.releases
            if (not component or r.component == component)
            and (r.in_flight if period is None
                 else r.window[0] <= period[1] and r.window[1] >= period[0])]
    rows.sort(key=lambda r: (r.window[0], r.label))
    title = "Releases in flight" if period is None else f"Releases {_day(*period)}"
    return Facts(title, tuple(f"{r.label} · {r.state} · {_day(*r.window)}" for r in rows)
                 or ("none",))


def _windows(g: Graph, today: date, period: tuple[date, date] | None) -> Facts:
    rows = [w for w in g.windows
            if (w.ends >= today if period is None
                else w.starts <= period[1] and w.ends >= period[0])]
    rows.sort(key=lambda w: (w.starts, w.name))
    title = "Freeze and blackout windows" + ("" if period is None else f" {_day(*period)}")
    return Facts(title, tuple(f"{w.name} · {w.kind} · {_day(w.starts, w.ends)}" for w in rows)
                 or ("none",))


def _scope(g: Graph, pick: Pick, keys_of: KeysOf, jira: JiraSource) -> Facts:
    title = f"Jira scope of {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    keys = sorted(keys_of(found.component, found.version))
    if not keys:
        return Facts(title, ("no Jira issues are recorded for this release",))
    try:
        issues = jira.issues(keys)
    except JiraUnavailable:
        return Facts(title, ("live status unavailable: Jira could not be reached", *keys),
                     outcome="unavailable")
    lines: list[str] = []
    notes: list[tuple[str, str]] = []
    still_open = 0
    for key in keys:
        issue = issues.get(key)
        if issue is None:  # counted as open: "we cannot see it" is not "it is finished"
            lines.append(f"{key} · not found in Jira")
            still_open += 1
            continue
        # A status name is typed by a Jira admin: printed only if it is plain words.
        status = issue.status if _STATUS.fullmatch(issue.status) else "unknown status"
        lines.append(f"{key} · {status}")
        still_open += not issue.done
        notes.append((key, f"{issue.summary}. {issue.description}"))
    lines.append(f"open: {still_open} of {len(keys)}")
    return Facts(title, tuple(lines), tuple(notes))


def _plain(text: str) -> str:
    """A label an admin typed in ServiceNow: printed only if it is plain words."""
    return text if _STATUS.fullmatch(text) else "unknown"


def _when(text: str) -> str:
    return text if _WHEN.fullmatch(text) else "not set"


def _change(g: Graph, pick: Pick, snow: ChangeSource | None) -> Facts:
    title = f"ServiceNow change for {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if snow is None:
        return _refused(title, "ServiceNow is not configured")
    try:
        change = snow.change(found.component, found.version)
    except ChangeUnavailable:
        return Facts(title, ("live change status unavailable: ServiceNow could not be reached",),
                     outcome="unavailable")
    if change is None:
        return Facts(title, ("no change request is recorded for this release",))
    lines = [f"{change.number} · {_plain(change.state)} · approval {_plain(change.approval)}",
             f"planned {_when(change.start)} to {_when(change.end)}",
             f"risk {_plain(change.risk)} · type {_plain(change.type)}"]
    graph_says = found.state in _APPROVED_IN_GRAPH
    if graph_says != (change.approval.strip().lower() == "approved"):
        lines.append(f"the graph and ServiceNow disagree: the graph "
                     f"{'records' if graph_says else 'does not record'} an approved change; "
                     f"ServiceNow approval is {_plain(change.approval)}")
    # The change's own words (short description, justification) are written by people and are not
    # needed for any line above, so they are left out of the facts altogether: nothing the model
    # reads or the page prints can carry them (SPEC-006-R4; a local model repeated a planted one
    # when they were in the data block).
    return Facts(title, tuple(lines))


_WHY_REFUSED = {
    "freeze": "the release is inside a freeze or blackout window",
    "state_final": "the release is already released, rolled back or cancelled",
    "check_blocking": "the readiness run found a blocking failure, so a go cannot be approved",
    "check_stale": "the readiness run is too old to back a go: run `make check` again",
    "unavailable": "the policy could not be read, so nothing can be approved",
}
Classify = Callable[..., Verdict]


def _propose(g: Graph, pick: Pick, sink: ProposalSink | None, actor: tuple[str, str],
             classify: Classify) -> Facts:
    """File one `release_records` proposal. Everything filed is built here from the validated
    component and version and the policy's verdict, never from text a person or model wrote."""
    title = f"Proposal for {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
        record = ReleaseRecords(found.component, found.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if sink is None:
        return _refused(title, "proposals are not configured here")
    frozen = in_freeze(g, found)
    # Each step is classed on its own; one `never` refuses the whole proposal.
    verdicts = [classify(step, found.state, frozen) for step in STEPS]
    verdict = next((v for v in verdicts if v.klass == "never"), verdicts[0])
    filed = sink.file(record, verdict, *actor)
    return _filed(title, record, verdict, filed)


def _filed(title: str, record: ReleaseRecords, verdict: Verdict, filed: Filed) -> Facts:
    label = f"{record.component} {record.version}"
    if filed.existing:
        if filed.refused:
            return Facts(title, (f"proposal {filed.number} was already refused for {label}",
                                 "it cannot be approved", "nothing has been created"),
                         outcome="refused")
        return Facts(title, (f"proposal {filed.number} is already on file for {label} "
                             "(filed in the last 4 hours)",
                             f"it waits for a person's approval: make decide ID={filed.number} "
                             "VERDICT=approve", "nothing has been created yet"))
    if verdict.klass == "never":
        why = _WHY_REFUSED.get(verdict.reason, "the policy does not allow it")
        return Facts(title, (f"proposal {filed.number} was refused by policy: {why}",
                             "it cannot be approved", "nothing has been created"),
                     outcome="refused")
    return Facts(title, (f"proposal {filed.number} filed for {label}: a Jira version and a "
                         "ServiceNow change",
                         "it waits for a person's approval: make decide "
                         f"ID={filed.number} VERDICT=approve",
                         "nothing has been created yet; this chat is paused until a person "
                         "decides and the executor records what happened"),
                 proposal=filed.number)


_NO_GO = re.compile(r"(?i)\bno[ -]?go\b")
_CUSTOMER = re.compile(r"(?i)\bcustomers?\b")
_CAB = re.compile(r"(?i)\bcab\b")


def _notes(g: Graph, pick: Pick, question: str, source: NotesSource | None) -> Facts:
    """The latest stored notes draft, read and never made (SPEC-010-R14). Which audience is read
    from the question: customer, CAB, else engineering."""
    audience = "customer" if _CUSTOMER.search(question) else (
        "cab" if _CAB.search(question) else "engineering")
    title = f"Release notes of {pick.component} {pick.version} ({audience})"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if source is None:
        return _refused(title, "release notes are not configured here")
    try:
        latest = source.latest(found.component, found.version)
    except NotesUnavailable:
        return Facts(title, ("the stored notes drafts could not be read",), outcome="unavailable")
    if latest is None:
        return Facts(title, ("no notes draft exists for this release yet",
                             "a person runs `make notes` to make one; the chat never makes one"))
    head = notes_store.header(found.label, audience, latest, source.max_age_minutes)
    quoted = tuple(f"{line.text} [{', '.join(line.cites)}]" for line in latest.lines[audience])
    if not quoted:
        return Facts(title, (*head, "this draft has no lines for this audience"))
    return Facts(title, (*head, *quoted),
                 tuple((", ".join(line.cites), line.text) for line in latest.lines[audience]),
                 quoted=len(quoted))


def _calendar(g: Graph, question: str, today: date) -> Facts:
    """What is going out this week, or in the period the question names (SPEC-010-R14). The same
    function `make calendar` prints, over the same graph, so the two cannot disagree."""
    period = find_range(question, today)
    start = period[0] if period else digest.monday(today)
    return Facts("The release calendar", tuple(digest.week(g, start)))


def _readiness(g: Graph, pick: Pick, source: ReadinessSource | None) -> Facts:
    """The latest stored readiness run, read and never run (SPEC-009-R11)."""
    title = f"Readiness of {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if source is None:
        return _refused(title, "readiness is not configured here")
    try:
        latest = source.latest(found.component, found.version)
    except ReadinessUnavailable:
        return Facts(title, ("the stored readiness runs could not be read",),
                     outcome="unavailable")
    if latest is None:
        return Facts(title, ("no readiness run exists for this release yet",
                             "a person runs `make check` to make one; the chat never runs it"))
    return Facts(title, readiness_store.lines(found.label, latest, source.max_age_minutes))


def _watch(g: Graph, pick: Pick, source: WatchSource | None) -> Facts:
    """The latest stored post-release watch, read and never run (SPEC-011-R13)."""
    title = f"Post-release watch of {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if source is None:
        return _refused(title, "the post-release watch is not configured here")
    try:
        latest = source.latest(found.component, found.version)
    except WatchUnavailable:
        return Facts(title, ("the stored watches could not be read",), outcome="unavailable")
    if latest is None:
        return Facts(title, ("no watch has run for this release yet",
                             "a person runs `make watch` after a deployment; the chat never "
                             "runs it"))
    return Facts(title, watch_store.lines(found.label, latest))


def _dora(g: Graph, question: str, source: DoraSource | None) -> Facts:
    """DORA's metrics from stored history, read and never run (SPEC-022-R7). A team named in the
    question narrows the answer; nothing else from the question is used."""
    title = "DORA metrics per team"
    if source is None:
        return _refused(title, "the DORA metrics are not configured here")
    try:
        rows = source.read()
    except DoraUnavailable:
        return Facts(title, ("the stored history could not be read",), outcome="unavailable")
    owners = {c.owner for c in g.components.values()}
    named = {o for o in owners
             if re.search(rf"(?i)(?<![\w-]){re.escape(o)}(?![\w-])", question)}
    if named:
        rows = [r for r in rows if r.team in named]
    return Facts(title, tuple(render_dora(rows)))


def _propose_go(g: Graph, pick: Pick, question: str, sink: ProposalSink | None,
                source: ReadinessSource | None, actor: tuple[str, str],
                classify: Classify) -> Facts:
    """File a go or no-go for one release, resting on its latest stored run. The call is what the
    person wrote ("no-go", else go); the run and its age come from the database, never from the
    model or the text. Policy refuses a go on a failing, unknown or stale run (R9)."""
    title = f"Go / no-go proposal for {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if sink is None or source is None:
        return _refused(title, "go / no-go proposals are not configured here")
    try:
        latest = source.latest(found.component, found.version)
    except ReadinessUnavailable:
        return Facts(title, ("the stored readiness runs could not be read",
                             "nothing has been filed"), outcome="unavailable")
    if latest is None:
        return Facts(title, ("no readiness run exists for this release yet",
                             "a person runs `make check` first", "nothing has been filed"),
                     outcome="refused")
    call = "no-go" if _NO_GO.search(question) else "go"
    record = GoNoGo(found.component, found.version, call, latest.run_id)
    verdict = classify(STEP_GO, found.state, in_freeze(g, found),
                       check=CheckInput(call, latest.verdict, latest.fresh))
    filed = sink.file(record, verdict, *actor)
    return _filed_go(title, record, verdict, filed)


def _propose_publish(g: Graph, pick: Pick, sink: ProposalSink | None, source: NotesSource | None,
                     actor: tuple[str, str], classify: Classify) -> Facts:
    """File a publish-notes proposal for one release's latest stored draft (SPEC-023-R1). The draft
    is named by its number, read from the database; nothing the person or model wrote reaches it.
    A missing, stale or customer-less draft files nothing; the executor re-checks it all later."""
    title = f"Publish-notes proposal for {pick.component} {pick.version}"
    try:
        found = release(g, pick.component, pick.version)
    except (UnknownName, ValueError) as exc:
        return _refused(title, str(exc))
    if sink is None or source is None:
        return _refused(title, "publishing notes is not configured here")
    try:
        latest = source.latest(found.component, found.version)
    except NotesUnavailable:
        return Facts(title, ("the stored notes could not be read", "nothing has been filed"),
                     outcome="unavailable")
    if latest is None:
        return Facts(title, ("no notes draft exists for this release yet",
                             "a person runs `make notes` first", "nothing has been filed"),
                     outcome="refused")
    if latest.stale:
        return Facts(title, (f"draft {latest.notes_id} is older than {source.max_age_minutes} "
                             "minutes", "a person runs `make notes` again",
                             "nothing has been filed"), outcome="refused")
    if not latest.lines.get("customer"):
        return Facts(title, (f"draft {latest.notes_id} has no customer lines to publish",
                             "nothing has been filed"), outcome="refused")
    record = PublishNotes(found.component, found.version, latest.notes_id,
                          notes_hash([line.text for line in latest.lines["customer"]]))
    verdict = classify(STEP_PUBLISH, found.state, in_freeze(g, found))
    filed = sink.file(record, verdict, *actor)
    label = f"{record.component} {record.version}"
    if verdict.klass == "never" or (filed.existing and filed.refused):
        why = _WHY_REFUSED.get(verdict.reason, "the policy does not allow it")
        head = "was already refused" if filed.existing else "was refused by policy: " + why
        return Facts(title, (f"proposal {filed.number} {head}", "it cannot be approved",
                             "nothing has been published"), outcome="refused")
    if filed.existing:
        return Facts(title, (f"proposal {filed.number} is already on file for {label}, draft "
                             f"{record.notes_id}",
                             f"it waits for a person's approval: make decide ID={filed.number} "
                             "VERDICT=approve", "nothing has been published yet"))
    return Facts(title, (f"proposal {filed.number} filed: publish the customer notes of {label}, "
                         f"draft {record.notes_id}",
                         "it waits for a person's approval: make decide "
                         f"ID={filed.number} VERDICT=approve",
                         "nothing has been published yet; this chat is paused until a person "
                         "decides and the executor records what happened"),
                 proposal=filed.number)


def _filed_go(title: str, record: GoNoGo, verdict: Verdict, filed: Filed) -> Facts:
    if verdict.klass == "never" or (filed.existing and filed.refused):
        why = _WHY_REFUSED.get(verdict.reason, "the policy does not allow it")
        head = ("was already refused" if filed.existing else "was refused by policy: " + why)
        return Facts(title, (f"proposal {filed.number} {head}", "it cannot be approved",
                             "nothing has been recorded"), outcome="refused")
    if filed.existing:
        return Facts(title, (f"proposal {filed.number} is already on file for {record.label} "
                             f"on readiness run {record.check_run_id}",
                             f"it waits for a person's approval: make decide ID={filed.number} "
                             "VERDICT=approve", "nothing has been recorded yet"))
    return Facts(title, (f"proposal {filed.number} filed: a {record.call} for {record.label}, "
                         f"resting on readiness run {record.check_run_id}",
                         "it waits for a person's approval: make decide "
                         f"ID={filed.number} VERDICT=approve",
                         "approving it only records the decision: nothing is released or "
                         "changed. This chat is paused until a person decides"),
                 proposal=filed.number)


QUOTE = 300


def _policy(question: str, kb: KnowledgeSource | None) -> Facts:
    title = "What the written policies say"
    if kb is None:
        return _refused(title, "policy search is not configured")
    try:
        passages = kb.search(question)
    except KnowledgeUnavailable:
        return Facts(title, ("policy search unavailable: Foundry IQ could not be reached",),
                     outcome="unavailable")
    if not passages:
        return Facts(title, ("no passage matches this question",))
    quotes = tuple(f"{p.file}: {flatten(p.text.lstrip('# '), QUOTE)}" for p in passages)
    return Facts(title, (f"{len(passages)} passage(s) found", *quotes),
                 tuple((p.file, p.text) for p in passages), quoted=len(quotes))


def run(pick: Pick, g: Graph, question: str, today: date, keys_of: KeysOf,
        jira: JiraSource, snow: ChangeSource | None = None,
        kb: KnowledgeSource | None = None, proposals: ProposalSink | None = None,
        actor: tuple[str, str] = ("", ""), classify: Classify = policy.classify,
        readiness: ReadinessSource | None = None,
        notes: NotesSource | None = None,
        watches: WatchSource | None = None,
        dora: DoraSource | None = None) -> Facts:
    name = pick.component
    if pick.lookup is Lookup.NONE:
        return _refused("I can answer these", *(
            meaning for lookup, meaning in (MENU | RULE_ONLY).items()
            if lookup is not Lookup.NONE))
    if pick.lookup is Lookup.RELEASE_ORDER:
        return _from_graph(g, "In flight, in a safe order", ["order"])
    if pick.lookup is Lookup.RELEASES:
        return _releases(g, name, find_range(question, today))
    if pick.lookup is Lookup.WINDOWS:
        return _windows(g, today, find_range(question, today))
    if pick.lookup is Lookup.POLICY:
        return _policy(question, kb)
    if pick.lookup is Lookup.CALENDAR:
        return _calendar(g, question, today)
    if pick.lookup is Lookup.DORA:
        return _dora(g, question, dora)
    if not name:
        return _refused("Which component?", ", ".join(sorted(g.components)))
    if pick.lookup in NEEDS_RELEASE and not pick.version:
        versions = ", ".join(r.version for r in g.releases if r.component == name)
        return _refused("Which release?", f"{name} has: {versions or 'none'}")
    if pick.lookup is Lookup.SCOPE:
        return _scope(g, pick, keys_of, jira)
    if pick.lookup is Lookup.CHANGE:
        return _change(g, pick, snow)
    if pick.lookup is Lookup.PROPOSE_RELEASE:
        return _propose(g, pick, proposals, actor, classify)
    if pick.lookup is Lookup.READINESS:
        return _readiness(g, pick, readiness)
    if pick.lookup is Lookup.WATCH:
        return _watch(g, pick, watches)
    if pick.lookup is Lookup.NOTES:
        return _notes(g, pick, question, notes)
    if pick.lookup is Lookup.PROPOSE_PUBLISH_NOTES:
        return _propose_publish(g, pick, proposals, notes, actor, classify)
    if pick.lookup is Lookup.PROPOSE_GO_NO_GO:
        return _propose_go(g, pick, question, proposals, readiness, actor, classify)
    if pick.lookup is Lookup.SHIPS_BEFORE:
        return _from_graph(g, f"What ships before {name} {pick.version}",
                           ["before", name, pick.version])
    word = pick.lookup.value  # upstream | downstream
    return _from_graph(g, f"{word.capitalize()} of {name}", [word, name])
