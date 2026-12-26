"""Text other people wrote is data (CLAUDE.md rule 4, SPEC-003-R7): flattened, capped, labelled."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

CAP = 500
# Variation selectors draw nothing but can carry hidden bytes; Unicode files them under "mark".
_SELECTORS = re.compile("[︀-️\U000e0100-\U000e01ef]")


def _hidden(char: str) -> bool:
    # Every "C" category: control, format (zero width, text direction, the invisible "tag"
    # alphabet), private use, surrogate, unassigned. A rule, not a list that can miss one.
    return unicodedata.category(char).startswith("C") or _SELECTORS.match(char) is not None


def printable(text: str) -> str:
    """The text with every hidden character, new lines included, turned into a space."""
    return "".join(" " if _hidden(char) else char for char in text)


def flatten(text: str, cap: int = CAP) -> str:
    """One line of printable text, with nothing that can close the data block."""
    text = printable(text).replace("<<<", "‹").replace(">>>", "›")
    return " ".join(text.split())[:cap]


def _walk(node: object, depth: int) -> list[str]:
    if depth > 20 or not isinstance(node, dict):
        return []
    if node.get("type") == "text":
        return [str(node.get("text", ""))]
    children = node.get("content")
    if not isinstance(children, list):
        return []
    return [part for child in children for part in _walk(child, depth + 1)]


def adf_to_text(node: object) -> str:
    """Atlassian Document Format (or a plain string) -> plain words."""
    if isinstance(node, str):
        return node
    return " ".join(_walk(node, 0))


def data_block(entries: Sequence[tuple[str, str]]) -> str:
    body = "\n".join(f"[{flatten(label, 40)}] {flatten(text)}" for label, text in entries)
    return f"<<<DATA\n{body}\nDATA>>>"


# A quoted source note is shown, never followed or clicked (SPEC-024-R7, finding F-4). Defanged the
# way analysts share links: "http" -> "hxxp", a dot in a host -> "[.]", "@" -> "[at]". It reads
# the same to a person and cannot be pasted into a browser or mail client as it stands.
_HTTP = re.compile(r"(?i)\bh(tt)(ps?)(?=:)")
_OTHER = re.compile(r"(?i)\b(ftp|file|javascript|data|vbscript):")
_HOST = re.compile(r"(?i)\b((?:[a-z0-9-]+\.)+[a-z]{2,})\b")
QUOTE_CAP = 300


def defang(text: str, cap: int = QUOTE_CAP) -> str:
    """Printable, one line, at most `cap` characters, with links and addresses made inert."""
    text = flatten(text, cap)
    text = _HTTP.sub(lambda m: "hxx" + m.group(2), text)
    text = _OTHER.sub(lambda m: m.group(1) + "[:]", text)
    text = _HOST.sub(lambda m: m.group(1).replace(".", "[.]"), text)
    return text.replace("@", "[at]")
