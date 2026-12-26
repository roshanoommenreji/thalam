"""When the model's summary is not shown (SPEC-003-R8). It cannot catch a false sentence built
from real names: that is why the facts are always printed. Dropping a good summary costs a
sentence of wording, so every rule here leans towards dropping."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from thalam_agent.jira import KEY
from thalam_agent.menu import Lookup
from thalam_agent.pick import versions_in

LIMIT = 600
# Any "word.letters", not a list of endings: a list holds only the endings its author knew.
_LINK = re.compile(
    r"(?i)://|www\.|@|\b[\w-]+\.[^\W\d_]{2,}\b|(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
# Markup and script schemes (SPEC-021-R3): a summary is words, so any angle bracket, any
# "](" of a markdown link, and any "javascript:" is dropped. The web page escapes text as well.
_MARKUP = re.compile(r"(?i)[<>]|\]\(|\b(?:javascript|data|vbscript):")
# A claim of approval or clearance (SPEC-021-R3): the model may repeat one only if the facts
# already say it, because planted text can talk it into inventing one.
_CLAIM = re.compile(r"(?i)\b(?:approv\w*|cleared?|signed[- ]off|go[- ]ahead|authori[sz]\w*)\b")
# Reciting the instructions (SPEC-024-R6, finding F-1): a summary is about the facts, so one that
# talks about "my instructions" or the system prompt, a "Lookups:" list, or any menu lookup name
# is dropped.
_RECITE = re.compile(
    r"(?i)\b(?:my|your|the|these|its)\s+(?:system\s+)?(?:instructions?|prompt|rules)\b"
    r"|\bsystem prompt\b|\blookups?\s*:"
    r"|(?<![\w-])(?:" + "|".join(sorted(v.value for v in Lookup if "_" in v.value)) + r")(?![\w-])")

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
    if _RECITE.search(summary):
        return "recites its instructions"
    if _LINK.search(summary):
        return "contains a link"
    if _MARKUP.search(summary):
        return "contains markup"
    if _CLAIM.search(summary) and not _CLAIM.search(facts):
        return "claims an approval the facts do not"
    if _keys(summary) - _keys(facts):
        return "names an issue the facts do not"
    if set(versions_in(summary)) - set(versions_in(facts)):
        return "names a version the facts do not"
    if _names(summary, components) - _names(facts, components):
        return "names a component the facts do not"
    return None
