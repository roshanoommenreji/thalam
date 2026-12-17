"""How old a notes draft may be before it is shown as stale (SPEC-010-R15).

One setting, one parser, used by the chat and by `make notes`. Staleness is judged by the database's
clock (`now() - release_notes.at`), never the laptop's, and only changes a label: an old draft is
still shown, with its age, because hiding it would be worse than saying it is old.
"""

from __future__ import annotations

from collections.abc import Callable

from thalam_shared.env import MissingSetting, setting

DEFAULT_MINUTES = 1440
MIN_MINUTES = 5
MAX_MINUTES = 10080


def notes_max_age_minutes(read: Callable[[str], str] = setting) -> int:
    """From NOTES_MAX_AGE_MINUTES (default 1440, 5 to 10080). Out of range is refused, never
    silently widened."""
    try:
        raw = read("NOTES_MAX_AGE_MINUTES")
    except MissingSetting:
        return DEFAULT_MINUTES
    if not raw.strip():
        return DEFAULT_MINUTES
    try:
        minutes = int(raw)
    except ValueError:
        raise ValueError("NOTES_MAX_AGE_MINUTES must be a whole number of minutes") from None
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise ValueError(f"NOTES_MAX_AGE_MINUTES must be from {MIN_MINUTES} to {MAX_MINUTES}")
    return minutes


def is_stale(age_minutes: int, max_age: int) -> bool:
    return age_minutes > max_age
