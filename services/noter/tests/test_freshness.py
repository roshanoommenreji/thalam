"""A draft past NOTES_MAX_AGE_MINUTES is shown as stale; the setting is range-checked
(SPEC-010-R15)."""
# covers: SPEC-010-R15

from __future__ import annotations

import pytest
from thalam_shared.env import MissingSetting
from thalam_shared.notes_age import is_stale, notes_max_age_minutes


def _read(value: str | None):  # type: ignore[no-untyped-def]
    def read(name: str) -> str:
        if value is None:
            raise MissingSetting(name)
        return value

    return read


@pytest.mark.parametrize("value", [None, "", "  "])
def test_unset_means_the_default_of_a_day(value: str | None) -> None:
    assert notes_max_age_minutes(_read(value)) == 1440


def test_a_value_in_range_is_used() -> None:
    assert notes_max_age_minutes(_read("90")) == 90


@pytest.mark.parametrize("value", ["4", "10081", "-3", "soon", "1.5"])
def test_a_value_outside_the_range_is_refused_not_widened(value: str) -> None:
    with pytest.raises(ValueError):
        notes_max_age_minutes(_read(value))


def test_stale_means_strictly_older_than_the_limit() -> None:
    assert not is_stale(1440, 1440) and is_stale(1441, 1440)
