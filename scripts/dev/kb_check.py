#!/usr/bin/env python3
"""`make kb-check`: the knowledge base answers, and the query key cannot write (SPEC-006-R7).

Uses the QUERY key only, the one the agent holds. The write probe tries to create an index with it:
a service that refuses is the proof that the agent cannot change the knowledge it reads.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from thalam_agent.knowledge import API_VERSION, KnowledgeUnavailable, LiveKnowledge
from thalam_shared.env import MissingSetting, setting

QUESTION = "how long should a rollback take after a failed verification"
EXPECT = "rollback-runbook.md"
Send = Callable[[Request], int]


def _status(request: Request) -> int:
    try:
        with urlopen(request, timeout=30) as response:  # noqa: S310 (https checked by LiveKnowledge)
            return int(response.status)
    except HTTPError as err:
        return err.code


def write_refused(endpoint: str, query_key: str, send: Send = _status) -> tuple[bool, int]:
    """(refused, status): a create with the query key must be 401 or 403."""
    url = f"{endpoint.rstrip('/')}/indexes('thalam-write-probe')?api-version={API_VERSION}"
    probe = Request(url,
                    data=json.dumps({"name": "thalam-write-probe", "fields": [
                        {"name": "id", "type": "Edm.String", "key": True}]}).encode(),
                    method="PUT",
                    headers={"api-key": query_key, "Content-Type": "application/json"})
    code = send(probe)
    return code in (401, 403), code


def main() -> int:
    try:
        endpoint, key = setting("SEARCH_ENDPOINT"), setting("SEARCH_QUERY_KEY")
        found = LiveKnowledge(endpoint, key).search(QUESTION)
        refused, code = write_refused(endpoint, key)
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)")
        return 2
    except (KnowledgeUnavailable, ValueError) as exc:
        print(f"Foundry IQ did not answer: {exc}")
        print("If the service was just made: a knowledge base needs semantic search on. The free "
              "plan has no charge, and Terraform's provider cannot set it on a free service, so "
              "once run: az search service update --name <SEARCH_SERVICE_NAME> "
              "--resource-group <resource group> --semantic-search free (Lab 05).")
        return 1
    ok = EXPECT in [p.file for p in found]
    print(f"{'PASS' if ok else 'FAIL'}  retrieve with the query key: {len(found)} passage(s), "
          f"{'includes' if ok else 'lacks'} {EXPECT}")
    print(f"{'PASS' if refused else 'FAIL'}  a write with the query key is refused (HTTP {code})")
    return 0 if ok and refused else 1


if __name__ == "__main__":
    sys.exit(main())
