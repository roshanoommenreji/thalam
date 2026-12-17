"""The facts behind a release's notes (SPEC-010-R1, R2).

Jira: `release_item` holds the keys, a capped summary and a status, loaded from Jira by the graph
loader. When a read-only Jira client is given, its answer refreshes the status and the summary and
the draft says "live"; if Jira cannot answer, the stored rows are used and it says "stored". An
issue Jira does not return keeps its stored status. Pull requests: seeded rows in `release_fact`.
Every title is flattened and capped; nothing here is trusted.
"""

from __future__ import annotations

from sqlalchemy import Connection, text
from thalam_agent.jira import JiraSource, JiraUnavailable
from thalam_agent.untrusted import flatten

from thalam_noter.model import INTERNAL, TITLE_CAP, Fact, FactSet


class UnknownRelease(Exception):
    pass


def release_row(connection: Connection, component: str, version: str) -> int | None:
    found = connection.execute(text(
        "SELECT r.id FROM release r JOIN component c ON c.id = r.component_id"
        " WHERE c.name = :c AND r.version = :v"),
        {"c": component, "v": version}).scalar_one_or_none()
    return None if found is None else int(found)


def _title(raw: str) -> tuple[str, bool]:
    clean = flatten(raw, TITLE_CAP + len(INTERNAL) + 1)
    internal = clean.lower().startswith(INTERNAL)
    if internal:
        clean = clean[len(INTERNAL):].strip()
    return clean[:TITLE_CAP], internal


def build_facts(connection: Connection, jira: JiraSource | None, component: str,
                version: str) -> FactSet:
    release_id = release_row(connection, component, version)
    if release_id is None:
        raise UnknownRelease(f"{component} {version}")
    items = connection.execute(text(
        "SELECT jira_key, summary, status FROM release_item WHERE release_id = :r"
        " ORDER BY jira_key"), {"r": release_id}).all()
    live = {}
    source = "none"
    if items:
        source = "stored"
        if jira is not None:
            try:
                live = jira.issues([row.jira_key for row in items])
                source = "live"
            except JiraUnavailable:
                live = {}
    facts: list[Fact] = []
    for row in items:
        issue = live.get(row.jira_key)
        raw = issue.summary if issue is not None else row.summary
        title, internal = _title(raw)
        if issue is not None:
            done = issue.done
        else:
            done = row.status.strip().lower() in ("done", "closed", "resolved")
        facts.append(Fact(f"jira:{row.jira_key}", "jira", title, "done" if done else "open",
                          internal))
    prs = connection.execute(text(
        "SELECT ref, title, status, internal FROM release_fact WHERE release_id = :r"
        " ORDER BY ref"), {"r": release_id}).all()
    for pr in prs:
        title, internal = _title(pr.title)
        facts.append(Fact(f"pr:{pr.ref}", "pr", title, pr.status, bool(pr.internal) or internal))
    facts.sort(key=lambda f: f.id)
    return FactSet(f"{component} {version}", tuple(facts), source if items else "none",
                   "seeded" if prs else "none")
