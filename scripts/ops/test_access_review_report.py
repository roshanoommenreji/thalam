"""`make access-review` names what ends soon and what has no end date (SPEC-020-R5)."""
# covers: SPEC-020-R5

from __future__ import annotations

import io
from datetime import date

import access_review as ar

REVIEW = """## Secrets and tokens

| Name | Kind | Held by | What it can do | Ends |
|---|---|---|---|---|
| `SOON_TOKEN` | token | x | y | 2026-12-30 |
| `LATER_TOKEN` | token | x | y | 2027-06-01 |
| `GONE_TOKEN` | token | x | y | 2026-12-01 |
| `NOBODY_KNOWS` | token | x | y | unknown |
| `FINE` | setting | x | y | none, because it is a name |
| `SLOPPY` | token | x | y | sometime |
"""


def test_a_token_near_its_end_is_named() -> None:
    r = ar.report(REVIEW, date(2026, 12, 25))
    assert dict(r.soon) == {"SOON_TOKEN": "2026-12-30", "GONE_TOKEN": "2026-12-01"}
    assert r.unknown == ["NOBODY_KNOWS"]
    assert r.bad == ["SLOPPY"]


def test_the_report_exits_zero_and_prints_the_names() -> None:
    out = io.StringIO()
    assert ar.main(date(2026, 12, 25), out) == 0
    printed = out.getvalue()
    assert "ends within 14 days" in printed and "no end date known" in printed
