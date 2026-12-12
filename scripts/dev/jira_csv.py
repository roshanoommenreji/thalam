#!/usr/bin/env python3
"""`make jira-csv`: the sandbox import file, built from the fixtures (SPEC-003-R12).

Jira's REST API cannot set an issue key; its CSV import can. So nothing here talks to Jira.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = {"SHOP": "Storefront", "CHK": "Checkout", "PRC": "Pricing", "FIN": "Finance"}
# The CSV importer can only use the statuses of Jira's default workflow, so the fixtures' names
# are mapped to the nearest one (SPEC-003-R12, amended 2026-12-12). "In Review" has no twin.
JIRA_STATUS = {"To Do": "Open", "In Progress": "In Progress", "In Review": "In Progress",
               "Done": "Closed"}
HEADER = ["Issue key", "Issue Type", "Summary", "Status", "Fix versions", "Description",
          "Project key", "Project name", "Project type"]


def build(root: Path) -> str:
    issues = json.loads((root / "evals/company/jira/search.json").read_text("utf-8"))["issues"]
    texts = yaml.safe_load((root / "evals/chat/jira_descriptions.yaml").read_text("utf-8"))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for issue in issues:
        key, fields = issue["key"], issue["fields"]
        project = key.split("-")[0]
        versions = fields["fixVersions"]
        if len(versions) != 1:
            raise SystemExit(f"{key}: the import file holds exactly one fix version per issue")
        status = JIRA_STATUS[fields["status"]["name"]]
        writer.writerow([key, "Task", fields["summary"], status, versions[0]["name"],
                         texts.get(key, ""), project, PROJECTS[project], "software"])
    return out.getvalue()


def main() -> int:
    target = ROOT / "build" / "jira-import.csv"
    target.parent.mkdir(exist_ok=True)
    target.write_text(build(ROOT), encoding="utf-8", newline="")
    print(f"wrote {target.relative_to(ROOT).as_posix()}: import it by hand (Lab 02)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
