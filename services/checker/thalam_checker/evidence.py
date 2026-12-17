"""Where CI, scan, image, SBOM and rollback-plan evidence comes from (SPEC-009-R6).

Five questions, one small interface. The checks never see where an answer came from, so a real
adapter (GitHub Actions, a scanner, a registry) replaces the seeded table without touching a check.
Each answer is `(value, ref)`: the value is `None` when nothing is known (no row, or a word the
interface does not recognise), which the checks read as `unknown`, never as a pass.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sqlalchemy import Connection, text


class Evidence(Protocol):
    source: str  # "seeded" or "live": the report says which, so a green fixture is not mistaken

    def ci(self, release_id: int) -> tuple[str | None, str]: ...  # "passed" | "failed"
    def scan(self, release_id: int) -> tuple[int | None, str]: ...  # critical findings
    def image(self, release_id: int) -> tuple[bool | None, str]: ...  # signed?
    def sbom(self, release_id: int) -> tuple[bool | None, str]: ...  # present?
    def rollback(self, release_id: int) -> tuple[bool | None, str]: ...  # a plan on file?


def _ci(value: str) -> str | None:
    return value if value in ("passed", "failed") else None


def _count(value: str) -> int | None:
    return int(value) if value.isdecimal() and len(value) <= 9 else None


def _signed(value: str) -> bool | None:
    return {"signed": True, "unsigned": False}.get(value)


def _present(value: str) -> bool | None:
    return {"present": True, "missing": False}.get(value)


class _Words:
    """Turns the table's words into the answers the checks read. A subclass says where the latest
    `(value, ref)` of a kind comes from; a word the interface does not know is `None`: unknown."""

    source = "seeded"

    def _latest(self, release_id: int, kind: str) -> tuple[str, str] | None:
        raise NotImplementedError

    def ci(self, release_id: int) -> tuple[str | None, str]:
        row = self._latest(release_id, "ci")
        return (None, "") if row is None else (_ci(row[0]), row[1])

    def scan(self, release_id: int) -> tuple[int | None, str]:
        row = self._latest(release_id, "scan")
        return (None, "") if row is None else (_count(row[0]), row[1])

    def image(self, release_id: int) -> tuple[bool | None, str]:
        row = self._latest(release_id, "image")
        return (None, "") if row is None else (_signed(row[0]), row[1])

    def sbom(self, release_id: int) -> tuple[bool | None, str]:
        row = self._latest(release_id, "sbom")
        return (None, "") if row is None else (_present(row[0]), row[1])

    def rollback(self, release_id: int) -> tuple[bool | None, str]:
        row = self._latest(release_id, "rollback")
        return (None, "") if row is None else (_present(row[0]), row[1])


class PostgresEvidence(_Words):
    """The seeded `release_evidence` table: the latest row of each kind for a release."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def _latest(self, release_id: int, kind: str) -> tuple[str, str] | None:
        row = self._connection.execute(
            text("SELECT value, ref FROM release_evidence WHERE release_id = :r AND kind = :k"
                 " ORDER BY at DESC, id DESC LIMIT 1"), {"r": release_id, "k": kind}).first()
        return None if row is None else (row.value, row.ref)


class FakeEvidence(_Words):
    """For tests: `answers[release_id]` maps a kind to `(value, ref)` in the table's own words."""

    def __init__(self, answers: Mapping[int, Mapping[str, tuple[str, str]]]) -> None:
        self._answers = answers

    def _latest(self, release_id: int, kind: str) -> tuple[str, str] | None:
        return self._answers.get(release_id, {}).get(kind)
