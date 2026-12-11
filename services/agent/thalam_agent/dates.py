"""Words in a question -> a date range (SPEC-003-R4). Code does date arithmetic, never the model."""

from __future__ import annotations

import re
from datetime import date, timedelta

_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _month(first: date) -> tuple[date, date]:
    following = (first + timedelta(days=32)).replace(day=1)
    return first, following - timedelta(days=1)


def find_range(question: str, today: date) -> tuple[date, date] | None:
    """The days the question asks about, both ends included, or None if it names none.

    A weekday means its next occurrence, today included.
    """
    found: list[date] = []
    for token in _ISO.findall(question):
        try:
            found.append(date.fromisoformat(token))
        except ValueError:
            continue
    if found:
        return min(found), max(found)
    q = question.lower()
    monday = today - timedelta(days=today.weekday())
    if "next week" in q:
        return monday + timedelta(days=7), monday + timedelta(days=13)
    if "this week" in q:
        return monday, monday + timedelta(days=6)
    if "next month" in q:
        return _month((today.replace(day=1) + timedelta(days=32)).replace(day=1))
    if "this month" in q:
        return _month(today.replace(day=1))
    if re.search(r"\btomorrow\b", q):
        return today + timedelta(days=1), today + timedelta(days=1)
    if re.search(r"\btoday\b", q):
        return today, today
    for index, name in enumerate(_DAYS):
        if re.search(rf"\b{name}\b", q):
            day = today + timedelta(days=(index - today.weekday()) % 7)
            return day, day
    return None
