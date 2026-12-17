"""Seed the fixture company's readiness evidence (SPEC-009-R6): `python -m thalam_checker.seed`.

Reads `evals/company/evidence.yaml` with `yaml.safe_load` and inserts a `release_evidence` row for a
release and kind only when the latest stored row for it is different, so running it twice adds
nothing. It writes as `thalam_loader`, the role that already loads the fixture company, and never
overwrites: evidence is append-only like everything else the gate reads.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import Connection, text

from thalam_checker.model import POINTER

KINDS = ("ci", "scan", "image", "sbom", "rollback")
VALUE = re.compile(r"[a-z0-9_.-]{1,40}")
LABEL = re.compile(r"([a-z0-9-]{1,40}) ([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})")
DEFAULT = Path("evals/company/evidence.yaml")


class SeedError(Exception):
    pass


@dataclass(frozen=True)
class Row:
    component: str
    version: str
    kind: str
    value: str
    ref: str


def parse(raw: str) -> list[Row]:
    """The file's rows, or SeedError naming the first thing wrong. Nothing is guessed."""
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or set(data) != {"releases"} or not isinstance(
            data["releases"], dict):
        raise SeedError("the file is `releases:` and a mapping of '<component> <version>'")
    rows: list[Row] = []
    for label, kinds in data["releases"].items():
        found = LABEL.fullmatch(str(label))
        if found is None or not isinstance(kinds, dict):
            raise SeedError("a release is '<component> <version>' with its evidence under it")
        for kind, answer in kinds.items():
            if kind not in KINDS or not isinstance(answer, dict) or set(answer) != {"value", "ref"}:
                raise SeedError(f"{label}: {kind} needs a known kind with a value and a ref")
            value, ref = str(answer["value"]), str(answer["ref"])
            if not VALUE.fullmatch(value) or not POINTER.fullmatch(ref):
                raise SeedError(f"{label}: {kind} has a value or ref outside the allowed pattern")
            rows.append(Row(found.group(1), found.group(2), kind, value, ref))
    return rows


def seed(connection: Connection, rows: list[Row]) -> tuple[int, list[str]]:
    """Insert what is new. Returns (rows added, releases the database does not have)."""
    added, missing = 0, []
    for row in rows:
        release_id = connection.execute(text(
            "SELECT r.id FROM release r JOIN component c ON c.id = r.component_id"
            " WHERE c.name = :c AND r.version = :v"), {"c": row.component, "v": row.version}
        ).scalar_one_or_none()
        if release_id is None:
            label = f"{row.component} {row.version}"
            if label not in missing:
                missing.append(label)
            continue
        latest = connection.execute(text(
            "SELECT value, ref FROM release_evidence WHERE release_id = :r AND kind = :k"
            " ORDER BY at DESC, id DESC LIMIT 1"), {"r": release_id, "k": row.kind}).first()
        if latest is not None and (latest.value, latest.ref) == (row.value, row.ref):
            continue
        connection.execute(text(
            "INSERT INTO release_evidence (release_id, kind, value, ref)"
            " VALUES (:r, :k, :v, :f)"),
            {"r": release_id, "k": row.kind, "v": row.value, "f": row.ref})
        added += 1
    return added, missing


def main(argv: list[str]) -> int:
    from thalam_shared.db import engine  # imported here so the parser tests need no settings

    path = Path(argv[0]) if argv else DEFAULT
    try:
        rows = parse(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, SeedError) as exc:
        print(f"seed-evidence: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    with engine("loader").begin() as connection:
        added, missing = seed(connection, rows)
    print(f"evidence seeded: {added} row(s) added")
    if missing:
        print("not in the database (run `make load` first): " + ", ".join(missing))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
