"""The release calendar as an iCalendar (RFC 5545) feed (SPEC-010-R12).

Pure: it takes the release graph and a clock and returns text. One all-day event per release in
flight, per freeze and per blackout, each with a UID that does not change between runs, so a
calendar client updates an event instead of adding a second one. Text in an event comes from names
people chose, so it is cleaned of control characters and escaped the way RFC 5545 section 3.3.11
says; a newline in a name becomes the two characters `\\n` and can never start a new property.
Lines are folded at 75 octets (section 3.1), never inside a UTF-8 character.

ServiceNow change windows (SPEC-023-R5) are not stored in the graph, so the caller reads them
(with the read-only ServiceNow account) and passes them to `change_events`. A change whose number
is not plain, or whose window does not parse, is a gap named in the weekly digest, never an event.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from thalam_shared.graph import Graph

PRODID = "-//Thalam//Release calendar//EN"
DOMAIN = "thalam.invalid"  # a name that cannot resolve: a UID needs a domain, not an address
FOLD = 75


@dataclass(frozen=True)
class Event:
    uid: str
    summary: str
    first: date
    last: date  # inclusive; the feed writes the day after, as DTEND for a date is exclusive
    category: str  # RELEASE | FREEZE | BLACKOUT


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-")


@dataclass(frozen=True)
class ChangeWindow:
    """One change request's planned window, as ServiceNow displays it: `YYYY-MM-DD HH:MM:SS`."""

    number: str
    start: str
    end: str


_NUMBER = re.compile(r"[A-Z]{3}[0-9]{5,10}")
_STAMP = "%Y-%m-%d %H:%M:%S"


def change_events(g: Graph, changes: Mapping[str, ChangeWindow | None]
                  ) -> tuple[list[Event], list[str]]:
    """(events, gaps) for the releases in flight. `changes` is keyed by the release label,
    `component version`. A gap is a release with no usable window, named for the digest."""
    found: list[Event] = []
    gaps: list[str] = []
    for r in g.releases:
        if not r.in_flight:
            continue
        w = changes.get(r.label)
        try:
            if w is None or not _NUMBER.fullmatch(w.number):
                raise ValueError("no plain change number")
            start, end = datetime.strptime(w.start, _STAMP), datetime.strptime(w.end, _STAMP)
            if end < start:
                raise ValueError("ends before it starts")
        except ValueError:
            gaps.append(r.label)
            continue
        found.append(Event(f"change-{_slug(w.number)}-{start:%Y%m%d}@{DOMAIN}",
                           f"Change {w.number} for {r.label}, {start:%H:%M} to {end:%H:%M}",
                           start.date(), end.date(), "CHANGE"))
    return found, sorted(gaps)


def events(g: Graph, extra: Sequence[Event] = ()) -> list[Event]:
    out = [Event(f"release-{_slug(r.component)}-{_slug(r.version)}@{DOMAIN}",
                 f"Release {r.label} ({r.state})", r.window[0], r.window[1], "RELEASE")
           for r in g.releases if r.in_flight]
    out += [Event(f"{w.kind}-{_slug(w.name)}-{w.starts:%Y%m%d}@{DOMAIN}",
                  f"{w.kind.capitalize()}: {w.name}", w.starts, w.ends, w.kind.upper())
            for w in g.windows]
    out += list(extra)
    return sorted(out, key=lambda e: (e.first, e.uid))


def _clean(text: str) -> str:
    return "".join(" " if unicodedata.category(c).startswith("C") else c for c in text)


def _escape_part(text: str) -> str:
    return _clean(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")


def escape(text: str) -> str:
    """RFC 5545 TEXT: backslash, semicolon and comma are escaped, a line break is `\\n`."""
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\\n".join(_escape_part(part) for part in parts)


def fold(line: str) -> list[str]:
    """The line cut at 75 octets, each continuation starting with one space."""
    out: list[str] = []
    current, size = "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        limit = FOLD if not out else FOLD - 1
        if size + width > limit:
            out.append(current)
            current, size = "", 0
        current += char
        size += width
    out.append(current)
    return [out[0], *(" " + part for part in out[1:])]


def render(items: list[Event], now: datetime) -> str:
    """The whole feed, CRLF line endings, ending in a final CRLF. `now` is UTC."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Thalam release calendar"]
    for e in items:
        lines += ["BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{e.first:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{e.last + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{escape(e.summary)}", f"CATEGORIES:{e.category}",
                  "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "".join(part + "\r\n" for line in lines for part in fold(line))
