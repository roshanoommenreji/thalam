"""Shared builders for the noter's tests: one release with Jira items and seeded pull requests."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_agent.jira import Issue, JiraUnavailable
from thalam_agent.model import ModelUnavailable, Usage
from thalam_noter.model import Fact, FactSet


def release(db: Session, component: str = "payments-gw", version: str = "3.2.1") -> int:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES (:c, 't', 'service', 'production', '')"), {"c": component})
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, :v"
                    " FROM component WHERE name = :c"), {"c": component, "v": version})
    return int(db.execute(text("SELECT id FROM release")).scalar_one())


def item(db: Session, release_id: int, key: str, summary: str, status: str = "Done") -> None:
    db.execute(text("INSERT INTO release_item (release_id, jira_key, summary, status)"
                    " VALUES (:r, :k, :s, :t)"),
               {"r": release_id, "k": key, "s": summary, "t": status})


def pr(db: Session, release_id: int, ref: str, title: str, internal: bool = False) -> None:
    db.execute(text("INSERT INTO release_fact (release_id, kind, ref, title, status, internal)"
                    " VALUES (:r, 'pr', :f, :t, 'merged', :i)"),
               {"r": release_id, "f": ref, "t": title, "i": internal})


class Jira:
    """A scripted read-only Jira: every key is done unless listed, or the whole call fails."""

    def __init__(self, open_keys: Sequence[str] = (), down: bool = False,
                 summaries: dict[str, str] | None = None) -> None:
        self.open_keys, self.down, self.summaries = set(open_keys), down, summaries or {}

    def issues(self, keys: Sequence[str]) -> dict[str, Issue]:
        if self.down:
            raise JiraUnavailable("URLError")
        return {k: Issue(k, "To Do" if k in self.open_keys else "Done", k not in self.open_keys,
                         self.summaries.get(k, f"summary of {k}"), "") for k in keys}


def facts(*pairs: tuple[str, str], release_name: str = "payments-gw 3.2.1",
          internal: tuple[str, ...] = ()) -> FactSet:
    """A fact set without a database: (id, title) pairs."""
    built = tuple(Fact(i, i.split(":")[0], t, "done" if i.startswith("jira") else "merged",
                       i in internal) for i, t in pairs)
    return FactSet(release_name, built, "live", "seeded")


class DownModel:
    """A model server that is not there."""

    name = "down"
    usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, object]) -> str:
        raise ModelUnavailable("ConnectionError")
