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
from thalam_shared.graph import Graph, UnknownName, release

from thalam_agent.dates import find_range
from thalam_agent.jira import JiraSource, JiraUnavailable
from thalam_agent.menu import MENU, NEEDS_RELEASE, Lookup, Pick
from thalam_agent.untrusted import printable

_STATUS = re.compile(r"[A-Za-z][A-Za-z ]{0,39}")
KeysOf = Callable[[str, str], list[str]]


@dataclass(frozen=True)
class Facts:
    title: str
    lines: tuple[str, ...]
    notes: tuple[tuple[str, str], ...] = ()
    outcome: str = "answered"  # answered | refused | unavailable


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


def run(pick: Pick, g: Graph, question: str, today: date, keys_of: KeysOf,
        jira: JiraSource) -> Facts:
    name = pick.component
    if pick.lookup is Lookup.NONE:
        return _refused("I can answer these", *(
            meaning for lookup, meaning in MENU.items() if lookup is not Lookup.NONE))
    if pick.lookup is Lookup.RELEASE_ORDER:
        return _from_graph(g, "In flight, in a safe order", ["order"])
    if pick.lookup is Lookup.RELEASES:
        return _releases(g, name, find_range(question, today))
    if pick.lookup is Lookup.WINDOWS:
        return _windows(g, today, find_range(question, today))
    if not name:
        return _refused("Which component?", ", ".join(sorted(g.components)))
    if pick.lookup in NEEDS_RELEASE and not pick.version:
        versions = ", ".join(r.version for r in g.releases if r.component == name)
        return _refused("Which release?", f"{name} has: {versions or 'none'}")
    if pick.lookup is Lookup.SCOPE:
        return _scope(g, pick, keys_of, jira)
    if pick.lookup is Lookup.SHIPS_BEFORE:
        return _from_graph(g, f"What ships before {name} {pick.version}",
                           ["before", name, pick.version])
    word = pick.lookup.value  # upstream | downstream
    return _from_graph(g, f"{word.capitalize()} of {name}", [word, name])
