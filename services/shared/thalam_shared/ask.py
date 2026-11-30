"""Ask the release graph from the command line (SPEC-002-R12): `make ask Q="before cart-api 2.3"`.

    python -m thalam_shared.ask before <component> <version>
    python -m thalam_shared.ask upstream <component>
    python -m thalam_shared.ask downstream <component>
    python -m thalam_shared.ask order

Reads Postgres as thalam_reader, in one REPEATABLE READ transaction, and answers with the
functions of thalam_shared.graph (K8); no model is called. Prints only names, versions, ranges,
states and dates, which the loader validated; never a description or a summary, which are free
text written by people Thalam must not obey (CLAUDE.md rule 4). Anything typed in that is echoed
back goes through repr(), so a planted terminal escape cannot reach the shell. What the database
holds is never echoed when it is refused: only a fixed sentence.

Exit codes: 0 answered; 3 answered with blockers, or the needs form a loop; 2 an unknown name,
bad input or a missing setting; 1 Postgres unreachable, or the graph it holds cannot be read.
An answer goes to stdout (also with exit 3); everything else goes to stderr.
"""

from __future__ import annotations

import sys
from datetime import date

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting
from thalam_shared.graph import (
    Answer,
    Graph,
    GraphError,
    UnknownName,
    downstream,
    must_ship_before,
    release_order,
    upstream,
)
from thalam_shared.graph_read import load_graph

ANSWERED, UNREACHABLE, BAD_INPUT, BLOCKED = 0, 1, 2, 3
SHAPES = {"before": 2, "upstream": 1, "downstream": 1, "order": 0}  # the words after the command
USAGE = ('usage: make ask Q="before <component> <version>", "upstream <component>", '
         '"downstream <component>" or "order"')
NOT_REACHABLE = ("Postgres is not reachable as thalam_reader: run `make db-up`, `make migrate`, "
                 "`make db-roles` and `make load`")
NOT_READABLE = ("the graph in Postgres cannot be read (a release has no events, or a need is not "
                "a version range): was it written by `make load`?")


def _well_formed(words: list[str]) -> bool:
    return bool(words) and SHAPES.get(words[0]) == len(words) - 1


def _window(window: tuple[date, date]) -> str:
    start, end = window
    return start.isoformat() if start == end else f"{start.isoformat()} to {end.isoformat()}"


def _before(a: Answer) -> list[str]:
    t = a.target
    lines = [f"{t.label} · {t.state} · window {_window(t.window)}"]
    if a.steps:
        lines.append("Ship first, in order:")
        for i, s in enumerate(a.steps, 1):
            prod = f"prod runs {s.prod}" if s.prod else "not in prod"
            lines.append(f"  {i}. {s.release.label} · {s.release.state} · "
                         f"{_window(s.release.window)} · {s.needed_by} needs {s.need.spec}, {prod}")
    else:
        lines.append("Ship first: nothing")
    if a.satisfied:
        lines.append("Already satisfied:")
        lines += [f"  - {s.need.component} {s.need.spec} (for {s.needed_by}) · prod runs {s.prod}"
                  for s in a.satisfied]
    if a.blockers:
        lines.append("Blockers:")
        lines += [f"  - {b.needed_by} needs {b.need.component} {b.need.spec}: {b.reason}"
                  for b in a.blockers]
    else:
        lines.append("Blockers: none")
    return lines


def answer(g: Graph, words: list[str]) -> tuple[int, list[str]]:
    """The exit code and the lines to print, for one question about g."""
    if not _well_formed(words):
        return BAD_INPUT, [USAGE]
    command, args = words[0], words[1:]
    try:
        if command == "before":
            result = must_ship_before(g, args[0], args[1])
            return (BLOCKED if result.blockers else ANSWERED), _before(result)
        if command in ("upstream", "downstream"):
            names = upstream(g, args[0]) if command == "upstream" else downstream(g, args[0])
            return ANSWERED, [f"{command} of {args[0]}:"] + ([f"  - {n}" for n in names]
                                                            or ["  none"])
        rows = [f"  {i}. {r.label} · {r.state} · {_window(r.window)}"
                for i, r in enumerate(release_order(g), 1)]
        return ANSWERED, ["In flight, in a safe order:"] + (rows or ["  none"])
    except (UnknownName, ValueError) as exc:
        return BAD_INPUT, [str(exc)]
    except GraphError as exc:
        return BLOCKED, [str(exc)]


def read_graph() -> Graph:
    """The graph as thalam_reader sees it: one REPEATABLE READ transaction, one snapshot, so a
    load running at the same moment cannot show a half-written graph (graph_read.load_graph
    leaves the isolation level and the transaction to its caller)."""
    reader = engine("reader").execution_options(isolation_level="REPEATABLE READ")
    with Session(reader) as session, session.begin():
        return load_graph(session)


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    words = sys.argv[1:] if argv is None else argv
    if not _well_formed(words):
        print(USAGE, file=sys.stderr)  # before the database is opened: nothing to answer from
        return BAD_INPUT
    try:
        g = read_graph()
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return BAD_INPUT
    except SQLAlchemyError:  # not printed: its text can hold the address and a statement
        print(NOT_REACHABLE, file=sys.stderr)
        return UNREACHABLE
    except (UnknownName, ValueError):  # not printed: make_graph's text quotes what the table held
        print(NOT_READABLE, file=sys.stderr)
        return UNREACHABLE
    code, lines = answer(g, words)
    print("\n".join(lines), file=sys.stdout if code in (ANSWERED, BLOCKED) else sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
