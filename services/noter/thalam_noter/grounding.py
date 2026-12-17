"""The grounding check (SPEC-010-R4, R5): is every claim in a line traceable to a cited fact?

Pure code, no model. The model is asked to cite the facts a line came from; this decides whether
to believe it. A line passes only if it cites, every cite is in the fact set, and it carries no
ticket key, version or number that is not in what it cites, no link and no markup. Its answer is
one fixed word or empty, so a reason can be stored and shown without carrying anyone's text.

What it cannot catch: a wrong claim made of allowed words ("FIN-411 is not fixed" over a fact that
says it is). That is why a rejected line becomes a template line built from the fact, and why the
text is never trusted just because it passed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from thalam_noter.model import FactSet

KEY = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")
VERSION = re.compile(r"\b\d+\.\d+\.\d+\b")
NUMBER = re.compile(r"\d+")
URL = re.compile(r"https?://|www\.", re.IGNORECASE)
MARKUP = re.compile(r"[<>`]|\]\(")


def check(text: str, cites: Sequence[str], facts: FactSet) -> str:
    """'' when the line is grounded, else one fixed reason word."""
    by_id = {fact.id: fact for fact in facts.facts}
    if not cites:
        return "no_cite"
    if any(cite not in by_id for cite in cites):
        return "unknown_cite"
    if URL.search(text):
        return "url"
    if MARKUP.search(text):
        return "markup"
    allowed = " ".join(f"{by_id[c].id} {by_id[c].title}" for c in cites) + f" {facts.release}"
    if set(KEY.findall(text)) - set(KEY.findall(allowed)):
        return "foreign_key"
    if set(VERSION.findall(text)) - set(VERSION.findall(allowed)):
        return "foreign_version"
    bare = VERSION.sub(" ", KEY.sub(" ", text))
    if set(NUMBER.findall(bare)) - set(NUMBER.findall(allowed)):
        return "foreign_number"
    return ""
