#!/usr/bin/env python3
"""`make jira-check`: the sandbox holds what the fixtures say, read with the read token."""

from __future__ import annotations

import csv
import io

import jira_csv
from thalam_agent.jira import JiraUnavailable, LiveJira
from thalam_agent.untrusted import flatten
from thalam_shared.env import MissingSetting, setting


def main() -> int:
    wanted = list(csv.DictReader(io.StringIO(jira_csv.build(jira_csv.ROOT))))
    try:
        jira = LiveJira(setting("JIRA_SANDBOX_CLOUD_ID"), setting("JIRA_SANDBOX_EMAIL"),
                        setting("JIRA_READ_TOKEN"))
        found = jira.issues([row["Issue key"] for row in wanted])
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)")
        return 2
    except (JiraUnavailable, ValueError) as exc:
        print(f"Jira did not answer: {exc}")
        return 1
    problems = []
    for row in wanted:
        issue = found.get(row["Issue key"])
        if issue is None:
            problems.append(f"{row['Issue key']}: missing")
            continue
        for what, want, got in (("status", row["Status"], issue.status),
                                ("summary", row["Summary"], issue.summary),
                                ("description", row["Description"], issue.description)):
            if flatten(want) != flatten(got):
                problems.append(f"{row['Issue key']}: {what} differs")
    print("\n".join(problems) or f"sandbox matches the fixtures: {len(wanted)} issues")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
