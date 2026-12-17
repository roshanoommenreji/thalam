"""Seed the fixture company's merged pull requests (SPEC-010-R1): `python -m thalam_noter.seed`.

Reads `evals/company/prs.yaml` with `yaml.safe_load` and inserts a `release_fact` row for a release
and ref only when none exists, so running it twice adds nothing. It writes as `thalam_loader`, the
role that already loads the fixture company, and never overwrites: facts are append-only.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import Connection, text

from thalam_noter.model import TITLE_CAP

REF = re.compile(r"[a-z0-9-]+#[0-9]+")
LABEL = re.compile(r"([a-z0-9-]{1,40}) ([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})")
DEFAULT = Path("evals/company/prs.yaml")


class SeedError(Exception):
    pass


@dataclass(frozen=True)
class Row:
    component: str
    version: str
    ref: str
    title: str
    internal: bool


def parse(raw: str) -> list[Row]:
    """The file's rows, or SeedError naming the first thing wrong. Nothing is guessed."""
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or set(data) != {"releases"} or not isinstance(
            data["releases"], dict):
        raise SeedError("the file is `releases:` and a mapping of '<component> <version>'")
    rows: list[Row] = []
    for label, prs in data["releases"].items():
        found = LABEL.fullmatch(str(label))
        if found is None or not isinstance(prs, list):
            raise SeedError("a release is '<component> <version>' with a list of pull requests")
        for pr in prs:
            if not isinstance(pr, dict) or set(pr) != {"ref", "title", "internal"}:
                raise SeedError(f"{label}: a pull request needs ref, title and internal")
            ref, title = str(pr["ref"]), str(pr["title"])
            if (not REF.fullmatch(ref) or not title or len(title) > TITLE_CAP
                    or not isinstance(pr["internal"], bool)):
                raise SeedError(f"{label}: {ref} has a ref, title or flag outside the pattern")
            rows.append(Row(found.group(1), found.group(2), ref, title, pr["internal"]))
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
        exists = connection.execute(text(
            "SELECT 1 FROM release_fact WHERE release_id = :r AND ref = :f"),
            {"r": release_id, "f": row.ref}).first()
        if exists is not None:
            continue
        connection.execute(text(
            "INSERT INTO release_fact (release_id, kind, ref, title, status, internal)"
            " VALUES (:r, 'pr', :f, :t, 'merged', :i)"),
            {"r": release_id, "f": row.ref, "t": row.title, "i": row.internal})
        added += 1
    return added, missing


def main(argv: list[str]) -> int:
    from thalam_shared.db import engine  # imported here so the parser tests need no settings

    path = Path(argv[0]) if argv else DEFAULT
    try:
        rows = parse(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, SeedError) as exc:
        print(f"seed-notes-sources: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    with engine("loader").begin() as connection:
        added, missing = seed(connection, rows)
    print(f"pull requests seeded: {added} row(s) added")
    if missing:
        print("not in the database (run `make load` first): " + ", ".join(missing))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
