"""What a note is made of (SPEC-010-R1).

A fact is one Jira issue in a release or one merged pull request (the CAB summary also cites a
readiness run, `check:198`, or `check:none` when there is none). Its id is the only thing a
note line may cite: `jira:FIN-411` or `pr:payments-gw#212`. Titles are written by people, so
they are flattened and capped here and only ever reach the model inside a data block
(CLAUDE.md rule 4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TITLE_CAP = 120
FACT_ID = re.compile(r"jira:[A-Z][A-Z0-9]+-[0-9]+|pr:[a-z0-9-]+#[0-9]+|check:(?:[0-9]+|none)")
INTERNAL = "[internal]"  # a summary that starts with this is left out of the customer notes


@dataclass(frozen=True)
class Fact:
    id: str  # "jira:FIN-411" or "pr:payments-gw#212"
    kind: str  # "jira" | "pr"
    title: str  # flattened, capped at TITLE_CAP
    status: str  # "done" | "open" for Jira, "merged" for a pull request
    internal: bool


@dataclass(frozen=True)
class FactSet:
    release: str  # "payments-gw 3.2.1"
    facts: tuple[Fact, ...]
    jira: str  # "live" | "stored" | "none": where the Jira status came from
    prs: str  # "seeded" | "none"


@dataclass(frozen=True)
class Line:
    text: str
    cites: tuple[str, ...]  # fact ids; never empty
    fallback: bool  # True when a template, not the model, wrote it


@dataclass(frozen=True)
class Draft:
    lines: tuple[Line, ...]
    drafted_by: str  # "model" if the model wrote at least one kept line, else "template"
    rejected: tuple[str, ...]  # a fixed reason word per model line the grounding check refused
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def fallbacks(self) -> int:
        return sum(1 for line in self.lines if line.fallback)


@dataclass(frozen=True)
class Readiness:
    """The latest stored readiness run for a release, in fixed words and pointers only."""

    run_id: int
    verdict: str  # "go" | "no-go"
    age_minutes: int
    change: str  # the change number pointer, or "" when the run had none
    blocking_failed: tuple[str, ...]  # check names, a fixed set
