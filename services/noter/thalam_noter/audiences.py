"""Three renderings of one draft (SPEC-010-R7, R8).

The facts and the grounded lines are the same for everyone; only what each reader sees changes.
Engineering: every line, with ids. Customer: only what has shipped (nothing that cites a
still-open issue), nothing internal, no ticket keys, pull-request numbers or the component's name;
a line that loses its meaning when those are removed is dropped. CAB: the latest readiness run and
the change first, then what is still open, then the lines. Lines built here are from fixed words and
pointers, so they need no grounding check: they cite the run (or `check:none`) or the fact they came
from.
"""

from __future__ import annotations

import re

from thalam_noter.draft import LINE_CAP, plain
from thalam_noter.model import Draft, Fact, FactSet, Line, Readiness

AUDIENCES = ("engineering", "customer", "cab")
_IDS = re.compile(r"\b(?:jira|pr):[^\s),;]+|\b[A-Z][A-Z0-9]+-\d+\b|#\d+")
_EMPTY = re.compile(r"\(\s*[,;]?\s*\)|\[\s*\]")
MIN_WORDS = 3


def strip_internal(text: str, component: str) -> str:
    """The line without ids, keys, pull-request numbers or the component's name."""
    text = _IDS.sub("", text)
    text = re.sub(re.escape(component), "", text, flags=re.IGNORECASE)
    text = _EMPTY.sub("", text)
    text = re.sub(r"\(\s*,", "(", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    text = re.sub(r"[:;,]\s*[:;,]+", ":", text)
    return " ".join(text.split()).strip(" :;,-")


def _customer(draft: Draft, facts: FactSet) -> list[Line]:
    component = facts.release.split(" ", 1)[0]
    left_out = {f.id for f in facts.facts if f.internal or f.status == "open"}
    by_id = {f.id: f for f in facts.facts}
    out: list[Line] = []
    for line in draft.lines:
        if any(cite in left_out for cite in line.cites):
            continue
        if line.fallback:  # a template line says "Done jira:FIN-1: title": the title is the news
            text = strip_internal(plain(by_id[line.cites[0]].title), component)
        else:
            text = strip_internal(line.text, component)
        if len(text.split()) >= MIN_WORDS:
            out.append(Line(text[:LINE_CAP], line.cites, line.fallback))
    return out


def _cab(draft: Draft, facts: FactSet, readiness: Readiness | None) -> list[Line]:
    if readiness is None:
        head = [Line("No readiness run on file for this release.", ("check:none",), True)]
    else:
        cite = (f"check:{readiness.run_id}",)
        blocked = (" Blocking: " + ", ".join(readiness.blocking_failed) + "."
                   if readiness.blocking_failed else "")
        head = [Line(f"Readiness run {readiness.run_id}, {readiness.age_minutes} minutes old: "
                     f"{readiness.verdict}.{blocked}", cite, True)]
        if readiness.change:
            head.append(Line(f"Change {readiness.change}.", cite, True))
    opened: list[Fact] = [f for f in facts.facts if f.kind == "jira" and f.status == "open"]
    open_lines = [Line(f"Still open: {f.id}: {plain(f.title)}"[:LINE_CAP], (f.id,), True)
                  for f in opened]
    return [*head, *open_lines, *draft.lines]


def render(audience: str, draft: Draft, facts: FactSet,
           readiness: Readiness | None) -> list[Line]:
    if audience == "engineering":
        return list(draft.lines)
    if audience == "customer":
        return _customer(draft, facts)
    if audience == "cab":
        return _cab(draft, facts, readiness)
    raise ValueError(f"no such audience: {audience}")
