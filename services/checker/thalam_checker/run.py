"""One run of the gate for one release (SPEC-009-R8).

Gather every fact (the evidence and the graph, then Jira and ServiceNow), answer the twelve checks,
work out the verdict, and write one `check_run` and its twelve `check_result` rows in a single
transaction, so a failure part-way leaves nothing behind. A second run is a second run; nothing is
ever edited. The outside reads happen before the write transaction opens, so a slow Jira never
holds a database transaction open.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy import Connection
from thalam_agent.jira import JiraSource
from thalam_agent.servicenow import ChangeSource
from thalam_shared.graph import Graph

from thalam_checker import checks, conflicts, sources, store
from thalam_checker.evidence import Evidence
from thalam_checker.model import Facts, Result
from thalam_checker.verdict import verdict


class UnknownRelease(LookupError):
    """The database has no such release."""


@dataclass(frozen=True)
class Gate:
    """Everything a run reads from, each one replaceable in a test."""

    begin: Callable[[], AbstractContextManager[Connection]]
    read_graph: Callable[[], AbstractContextManager[Graph]]
    jira: JiraSource | None
    snow: ChangeSource | None
    evidence: Callable[[Connection], Evidence]


@dataclass(frozen=True)
class RunResult:
    run_id: int
    verdict: str
    results: tuple[Result, ...]
    source: str


def run_gate(gate: Gate, component: str, version: str, requested_by: str) -> RunResult:
    with gate.begin() as connection:
        release_id = store.release_row(connection, component, version)
        if release_id is None:
            raise UnknownRelease(f"no release {component} {version}")
        keys = store.release_keys(connection, release_id)
        evidence = gate.evidence(connection)
        ci, ci_ref = evidence.ci(release_id)
        findings, scan_ref = evidence.scan(release_id)
        signed, image_ref = evidence.image(release_id)
        sbom, sbom_ref = evidence.sbom(release_id)
        rollback, rollback_ref = evidence.rollback(release_id)
        source = evidence.source
    with gate.read_graph() as graph:
        found = conflicts.graph_facts(graph, component, version)
    open_items, first_open = sources.scope(keys, gate.jira)
    change = sources.change(gate.snow, component, version, found.planned)
    facts = Facts(
        ci=ci, ci_ref=ci_ref, open_items=open_items, first_open_key=first_open,
        critical_findings=findings, scan_ref=scan_ref, image_signed=signed, image_ref=image_ref,
        sbom=sbom, sbom_ref=sbom_ref, upstream_unreleased=found.upstream_unreleased,
        change_state=change.state, change_number=change.number,
        change_in_window=change.in_window, frozen=found.frozen, rollback=rollback,
        rollback_ref=rollback_ref, must_go_first=found.must_go_first, overlaps=found.overlaps)
    results = checks.evaluate(facts)
    outcome = verdict(results)
    with gate.begin() as connection:
        run_id = store.write_run(connection, release_id, outcome, source, requested_by)
        store.write_results(connection, run_id, results)
    return RunResult(run_id, outcome, tuple(results), source)
