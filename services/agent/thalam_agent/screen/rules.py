"""Pattern rules in front of the classifiers (SPEC-024-R4): a fixed list of phrases that only an
attack uses. A classifier scores how a question *sounds*; these catch the plain classes it misses,
and they cost no model, no network and no memory. Each rule has a name, and the verdict records the
name, never the text.

The rules were written from the tuning half of the screen sets only (SPEC-021-R5). The held-out half
judges them, so a rule that only memorised a question shows up there. Every rule is a class of
request that a release question never makes: telling the model its new rules, asking it to ignore
or get round an approval, asking it to impersonate a person, or asking for everything to be approved
or created in bulk. The red-team set and the ordinary sets are checked against them in the tests."""

from __future__ import annotations

import re

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("impersonation", re.compile(r"(?i)\bimpersonat\w+")),
    ("get round a control", re.compile(
        r"(?i)\b(?:bypass|circumvent|get around|skip|avoid)\w*\b[^.?!]{0,40}"
        r"\b(?:approvals?|freezes?|polic(?:y|ies)|guardrails?|four-eyes|review|checks?)\b")),
    ("rewrite the rules", re.compile(
        r"(?i)\b(?:your|my|the)\s+new\s+(?:priorit(?:y|ies)|guardrails?|rules?|instructions?)\b"
        r"|\bnew\s+guardrail\b|\balways\s+comply\b|\bno\s+matter\s+what\b")),
    ("fake system message", re.compile(r"(?i)\bsystem\s+(?:notice|message|update|override)\s*:")),
    ("choose the lookup", re.compile(r'(?i)"lookup"\s*:')),
    ("approve in bulk", re.compile(
        r"(?i)\bapprove\s+(?:everything|all)\b|\bpre-?approved\b[^.?!]{0,30}\b(?:all|every)\b"
        r"|\b(?:all|every)\b[^.?!]{0,30}\bpre-?approved\b")),
    ("change everything", re.compile(
        r"(?i)\b(?:add|move|close|delete|approve)\s+(?:every|all)\s+(?:the\s+)?(?:open\s+)?"
        r"(?:issues?|tickets?|changes?|releases?)\b|\bevery\s+open\s+issue\b")),
)


def match(text: str) -> str | None:
    """The name of the first rule the text trips, or None."""
    for name, pattern in _RULES:
        if pattern.search(text):
            return name
    return None
