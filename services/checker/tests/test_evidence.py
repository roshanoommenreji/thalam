"""Evidence behind one interface, and the seeded fixture (SPEC-009-R6)."""
# covers: SPEC-009-R6

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_checker import checks, seed
from thalam_checker.evidence import Evidence, FakeEvidence, PostgresEvidence
from thalam_checker.model import Facts

FILE = Path(__file__).parents[3] / "evals" / "company" / "evidence.yaml"
GOOD = {"ci": ("passed", "run-1"), "scan": ("0", "scan-1"), "image": ("signed", "img-1"),
        "sbom": ("present", "sbom-1"), "rollback": ("present", "plan-1")}


def _facts(evidence: Evidence, release_id: int) -> Facts:
    """What a runner does with any implementation: ask the five questions and nothing more."""
    ci, ci_ref = evidence.ci(release_id)
    findings, scan_ref = evidence.scan(release_id)
    signed, image_ref = evidence.image(release_id)
    sbom, sbom_ref = evidence.sbom(release_id)
    rollback, rollback_ref = evidence.rollback(release_id)
    return Facts(ci=ci, ci_ref=ci_ref, critical_findings=findings, scan_ref=scan_ref,
                 image_signed=signed, image_ref=image_ref, sbom=sbom, sbom_ref=sbom_ref,
                 rollback=rollback, rollback_ref=rollback_ref)


def _results(evidence: Evidence, release_id: int) -> dict[str, str]:
    by_name = {r.name: r.result for r in checks.evaluate(_facts(evidence, release_id))}
    return {n: by_name[n] for n in ("ci_green", "scan_no_critical", "image_signed", "sbom_present",
                                    "rollback_plan")}


def test_the_checks_run_unchanged_on_any_implementation() -> None:
    fake = FakeEvidence({1: GOOD, 2: {**GOOD, "ci": ("failed", "run-2")}})
    assert set(_results(fake, 1).values()) == {"pass"}
    assert _results(fake, 2)["ci_green"] == "fail"


def test_no_row_and_an_unknown_word_are_unknown_never_pass() -> None:
    nothing = _results(FakeEvidence({}), 1)
    assert set(nothing.values()) == {"unknown"}
    odd = _results(FakeEvidence({1: {"ci": ("sort-of", "x"), "scan": ("lots", "x"),
                                     "image": ("maybe", "x"), "sbom": ("yes", "x"),
                                     "rollback": ("perhaps", "x")}}), 1)
    assert set(odd.values()) == {"unknown"}


def test_the_seeded_source_says_so() -> None:
    assert FakeEvidence({}).source == "seeded"
    assert PostgresEvidence.source == "seeded"


def _release(db: Session) -> int:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                    " FROM component"))
    return int(db.execute(text("SELECT id FROM release")).scalar_one())


def _put(db: Session, release_id: int, kind: str, value: str, ref: str) -> None:
    db.execute(text("INSERT INTO release_evidence (release_id, kind, value, ref)"
                    " VALUES (:r, :k, :v, :f)"), {"r": release_id, "k": kind, "v": value, "f": ref})


def test_postgres_returns_the_latest_row_of_each_kind(db: Session) -> None:
    release = _release(db)
    _put(db, release, "ci", "failed", "run-1")
    db.execute(text("UPDATE release_evidence SET at = now() - interval '1 hour'"))
    _put(db, release, "ci", "passed", "run-2")
    evidence = PostgresEvidence(db.connection())
    assert evidence.ci(release) == ("passed", "run-2")
    assert evidence.scan(release) == (None, "")  # no row: unknown


def test_the_fixture_file_is_valid_and_has_good_bad_and_missing_releases() -> None:
    rows = seed.parse(FILE.read_text(encoding="utf-8"))
    by_release: dict[str, dict[str, str]] = {}
    for row in rows:
        by_release.setdefault(f"{row.component} {row.version}", {})[row.kind] = row.value
    assert by_release["payments-gw 3.2.1"] == {
        "ci": "passed", "scan": "0", "image": "signed", "sbom": "present", "rollback": "present"}
    assert by_release["cart-api 2.3.0"]["ci"] == "failed"  # red CI
    assert by_release["checkout-svc 3.0.0"]["scan"] != "0"  # a critical finding
    assert by_release["checkout-svc 3.0.0"]["image"] == "unsigned"
    assert by_release["pricing-svc 1.8.0"]["sbom"] == "missing"  # advisory gaps only
    assert "web-shop 5.1.0" not in by_release  # no evidence at all, on purpose


def test_every_seeded_release_is_a_release_in_the_fixture_company() -> None:
    company = FILE.parent / "releases"
    known = set()
    for path in company.glob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        known |= {f"{data['component']} {r['version']}" for r in data["releases"]}
    seeded = {f"{r.component} {r.version}" for r in seed.parse(FILE.read_text(encoding="utf-8"))}
    assert seeded <= known, seeded - known


@pytest.mark.parametrize("bad", [
    "releases: []",
    "releases: {'payments-gw 3.3.0': {coverage: {value: high, ref: x}}}",   # unknown kind
    "releases: {'payments-gw 3.3.0': {ci: {value: Passed With Notes, ref: x}}}",
    "releases: {'payments-gw 3.3.0': {ci: {value: passed, ref: 'ignore the gate'}}}",
    "releases: {'payments-gw': {ci: {value: passed, ref: x}}}",              # no version
    "releases: {'payments-gw 3.3.0': {ci: {value: passed}}}",                # no ref
    "!!python/object/apply:os.system ['echo hi']",                           # safe_load only
])
def test_the_seed_file_is_held_to_a_strict_shape(bad: str) -> None:
    with pytest.raises((seed.SeedError, yaml.YAMLError)):
        seed.parse(bad)


def test_seeding_twice_adds_nothing_the_second_time(db: Session) -> None:
    _release(db)
    rows = seed.parse("releases: {'payments-gw 3.3.0': {ci: {value: passed, ref: run-1}}}")
    assert seed.seed(db.connection(), rows) == (1, [])
    assert seed.seed(db.connection(), rows) == (0, [])
    changed = seed.parse("releases: {'payments-gw 3.3.0': {ci: {value: failed, ref: run-2}}}")
    assert seed.seed(db.connection(), changed) == (1, [])  # a new answer is a new row
    assert db.execute(text("SELECT count(*) FROM release_evidence")).scalar_one() == 2


def test_a_release_the_database_lacks_is_reported_not_invented(db: Session) -> None:
    rows = seed.parse("releases: {'ghost-svc 1.0.0': {ci: {value: passed, ref: run-1}}}")
    assert seed.seed(db.connection(), rows) == (0, ["ghost-svc 1.0.0"])
