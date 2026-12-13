#!/usr/bin/env python3
"""`make snow-check`: the instance holds what the fixtures say, read with the read user only."""

from __future__ import annotations

import json
import sys

import snow_seed
from thalam_agent.servicenow import ChangeUnavailable, LiveServiceNow
from thalam_agent.untrusted import flatten
from thalam_shared.env import MissingSetting, setting


def main() -> int:
    wanted = json.loads(snow_seed.FIXTURE.read_text(encoding="utf-8"))["result"]
    try:
        source = LiveServiceNow(setting("SERVICENOW_BASE_URL"), setting("SERVICENOW_READ_USER"),
                                setting("SERVICENOW_READ_PASSWORD"))
        problems: list[str] = []
        for row in wanted:
            component, _, version = row["_correlation"].partition("@")
            found = source.change(component, version)
            if found is None:
                problems.append(f"{row['_correlation']}: missing")
                continue
            for what, want, got in (("state", row["state"], found.state),
                                    ("approval", row["approval"], found.approval),
                                    ("risk", row["risk"], found.risk),
                                    ("type", row["type"], found.type),
                                    ("short description", row["short_description"],
                                     found.short_description)):
                if flatten(want) != flatten(got):
                    problems.append(f"{row['_correlation']}: {what} differs")
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)")
        return 2
    except (ChangeUnavailable, ValueError) as exc:
        print(f"ServiceNow did not answer: {exc}")
        return 1
    print("\n".join(problems) or f"instance matches the fixtures: {len(wanted)} changes")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
