"""The runner's output in fixed words (SPEC-010-R11).

Line text came through the grounding check or a template, so it is safe to print, but the header and
the counts are fixed words and numbers, and a reader can see at once whether the model wrote any of
it, which sources were live, and how many lines fell back.
"""

from __future__ import annotations

from thalam_noter.run import Result

TITLES = {"engineering": "Engineering changelog", "customer": "Customer notes",
          "cab": "CAB summary"}


def render(got: Result) -> list[str]:
    made, found = got.draft, got.facts
    out = [f"release notes for {found.release}: draft {got.notes_id}",
           f"lines {sum(len(v) for v in got.rendered.values())}, fell back "
           f"{sum(1 for v in got.rendered.values() for line in v if line.fallback)}, "
           f"jira {found.jira}, prs {found.prs}, drafted by {made.drafted_by}, "
           f"rejected {len(made.rejected)}"]
    for audience, lines in got.rendered.items():
        out += ["", f"{TITLES[audience]}:"]
        out += [f"  - {line.text}" for line in lines] or ["  (nothing for this audience)"]
    if found.prs == "seeded":
        out += ["", "pull requests are seeded: no real Git host stands behind them"]
    return out
