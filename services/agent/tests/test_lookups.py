# covers: SPEC-003-R4
from __future__ import annotations

from datetime import date

import pytest
from thalam_agent.dates import find_range

FRIDAY = date(2026, 12, 11)


@pytest.mark.parametrize(("question", "expected"), [
    ("what is going out today?", (date(2026, 12, 11), date(2026, 12, 11))),
    ("and tomorrow?", (date(2026, 12, 12), date(2026, 12, 12))),
    ("what ships on Thursday?", (date(2026, 12, 17), date(2026, 12, 17))),
    ("anything on friday", (date(2026, 12, 11), date(2026, 12, 11))),
    ("releases this week", (date(2026, 12, 7), date(2026, 12, 13))),
    ("releases next week", (date(2026, 12, 14), date(2026, 12, 20))),
    ("blackouts this month", (date(2026, 12, 1), date(2026, 12, 31))),
    ("freezes next month", (date(2027, 1, 1), date(2027, 1, 31))),
    ("between 2026-12-20 and 2026-12-01", (date(2026, 12, 1), date(2026, 12, 20))),
    ("what depends on cart-api?", None),
    ("on 2026-13-45", None),
])
def test_code_turns_words_into_dates(question: str, expected: tuple[date, date] | None) -> None:
    assert find_range(question, FRIDAY) == expected
