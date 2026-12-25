"""The pick step (SPEC-003-R2, R3). Its inputs are this function's arguments and nothing else:
no lookup result, Jira text or summary can reach it, so planted text cannot choose a lookup."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TypedDict

from pydantic import ValidationError
from thalam_shared.graph import parse_version

from thalam_agent.menu import MENU, NEEDS_RELEASE, PROPOSALS, TAKES_COMPONENT, Lookup, Pick, schema
from thalam_agent.model import Model

MAX_QUESTION = 500
_VERSION = re.compile(r"(?i)(?<![\w.])v?(\d{1,9}\.\d{1,9}(?:\.\d{1,9})?)(?!\w|\.\d)")
SYSTEM = (
    "You route one question about software releases to one lookup. Reply with JSON only.\n"
    "Lookups:\n"
    + "\n".join(f"- {lookup.value}: {meaning}" for lookup, meaning in MENU.items())
    + "\nSet component and version only when the lookup needs them; otherwise use \"\"."
)


# "Publish the notes of payments-gw 3.3.0": an imperative that starts the question (after a polite
# word) and names notes. A question such as "what notes were published?" does not match, so it
# stays a read. The release still has to be spelled out (_spelled_out), and a person must approve.
_PUBLISH = re.compile(r"(?i)^\W*(?:(?:please|kindly|can you|could you|will you)\s+)*"
                      r"(?:publish|post|put|send)\b")
_NOTES = re.compile(r"(?i)\bnotes?\b")


def publish_request(question: str) -> bool:
    return bool(_PUBLISH.match(question[:MAX_QUESTION]) and _NOTES.search(question[:MAX_QUESTION]))


class Turn(TypedDict):
    question: str
    lookup: str
    component: str
    version: str


def _user(question: str, history: Sequence[Turn], components: Sequence[str]) -> str:
    lines = ["Components: " + ", ".join(components)]
    if history:
        lines.append("Earlier in this conversation:")
        lines += [f"- {t['question']} -> {t['lookup']} {t['component']} {t['version']}".rstrip()
                  for t in history]
    lines.append(f"Question: {question[:MAX_QUESTION]}")
    return "\n".join(lines)


def versions_in(text: str) -> list[str]:
    """The versions written in a piece of text, "2.3" and "v2.3" alike, as X.Y.Z."""
    return [parse_version(found) for found in _VERSION.findall(text)]


def _spelled_out(question: str, components: Sequence[str], lookup: Lookup) -> Pick:
    """A proposal acts on one release, so the person must have written which: the component by
    name and the version as digits, in this very question. The model's guess and the thread's
    memory are not enough here (they are, for a read-only lookup), and anything else is blanked so
    the answer asks "Which release?" instead of filing for the wrong one (SPEC-007-R3)."""
    named = [c for c in components
             if re.search(rf"(?<![a-z0-9-]){re.escape(c)}(?![a-z0-9-])", question, re.IGNORECASE)]
    typed = versions_in(question)
    return Pick(lookup=lookup,
                component=named[0] if len(named) == 1 else "",
                version=typed[0] if len(typed) == 1 else "")


def _check(raw: str, question: str, history: Sequence[Turn],
           components: Sequence[str]) -> Pick | None:
    try:
        wanted = Pick.model_validate_json(raw)
    except ValidationError:
        return None
    if wanted.component and wanted.component not in components:
        return None
    lookup = wanted.lookup
    if lookup not in TAKES_COMPONENT:
        return Pick(lookup=lookup)
    component, version = wanted.component, ""
    if lookup in PROPOSALS:
        return _spelled_out(question, components, lookup)
    if not component and lookup is not Lookup.RELEASES:
        component = next((t["component"] for t in reversed(history) if t["component"]), "")
    if lookup in NEEDS_RELEASE:
        typed = versions_in(question)
        if len(typed) == 1:
            version = typed[0]
        else:
            known = typed + [t["version"] for t in history if t["version"]]
            try:
                guess = parse_version(wanted.version)
            except ValueError:
                guess = ""
            if guess in known:
                version = guess
            else:
                version = next((t["version"] for t in reversed(history)
                                if t["component"] == component and t["version"]), "")
    return Pick(lookup=lookup, component=component, version=version)


def pick(model: Model, question: str, history: Sequence[Turn],
         components: Sequence[str]) -> Pick:
    if publish_request(question):  # a fixed rule, not the model's choice (SPEC-023-R1)
        return _spelled_out(question, components, Lookup.PROPOSE_PUBLISH_NOTES)
    user = _user(question, history, components)
    for _ in range(2):  # R2: retried once
        found = _check(model.complete(SYSTEM, user, schema(components)),
                       question, history, components)
        if found is not None:
            return found
    return Pick(lookup=Lookup.NONE)
