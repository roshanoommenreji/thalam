"""When the model's summary is not shown (SPEC-003-R8). It cannot catch a false sentence built
from real names: that is why the facts are always printed. Dropping a good summary costs a
sentence of wording, so every rule here leans towards dropping."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from thalam_agent.jira import KEY
from thalam_agent.pick import versions_in

LIMIT = 600
# Any "word.letters", not a list of endings: a list holds only the endings its author knew.
_LINK = re.compile(
    r"(?i)://|www\.|@|\b[\w-]+\.[^\W\d_]{2,}\b|(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
_ANY_KEY = re.compile(KEY.pattern, re.IGNORECASE)
# What a credential looks like (SPEC-018-R6): the well-known prefixes, a bearer header, a JWT, and
# any long unbroken run of letters and digits. Dropping a good sentence costs wording only.
_SECRET = re.compile(
    r"(?i)\b(?:ghp|gho|ghu|ghs|ghr)_\w{16,}|github_pat_\w{16,}|\bsk-[\w-]{12,}|\bxox[abprs]-[\w-]{8,}"
    r"|\bAKIA[0-9A-Z]{12,}|\beyJ[\w-]{8,}\.|\bbearer\s+\S{12,}"
    r"|(?=[\w+/=~-]*\d)(?=[\w+/=~-]*[a-z])[\w+/=~-]{32,}")


def _keys(text: str) -> set[str]:
    return {found.upper() for found in _ANY_KEY.findall(text)}


def _names(text: str, components: Iterable[str]) -> set[str]:
    return {name for name in components
            if re.search(rf"(?i)(?<![\w-]){re.escape(name)}(?![\w-])", text)}


def check(summary: str, facts: str, components: Iterable[str]) -> str | None:
    """None if the summary may be shown, else why not."""
    components = list(components)
    # NFKC turns look-alikes, such as a full-width dot, into the plain character.
    summary = unicodedata.normalize("NFKC", summary)
    if not summary.strip():
        return "empty"
    if len(summary) > LIMIT:
        return "too long"
    if _SECRET.search(summary):
        return "contains a secret-shaped string"
    if _LINK.search(summary):
        return "contains a link"
    if _keys(summary) - _keys(facts):
        return "names an issue the facts do not"
    if set(versions_in(summary)) - set(versions_in(facts)):
        return "names a version the facts do not"
    if _names(summary, components) - _names(facts, components):
        return "names a component the facts do not"
    return None
