#!/usr/bin/env python3
"""`make kb-load`: build Thalam's knowledge base in Foundry IQ from the repo's policy files.

One keyword index, one search-index knowledge source, one knowledge base at `minimal` effort, no
model and no embedding (SPEC-006-R7). Uses the ADMIN key, which only this script and `kb_check.py`
read; the agent holds the query key. Idempotent: every call is a PUT or a merge-or-upload.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from thalam_agent.knowledge import API_VERSION, INDEX, KNOWLEDGE_BASE, SEMANTIC, SOURCE
from thalam_shared.env import MissingSetting, setting

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "evals" / "company" / "knowledge"
Send = Callable[[Request], bytes]


def documents(folder: Path = CORPUS) -> list[dict[str, str]]:
    docs = []
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        title = text.splitlines()[0].lstrip("# ").strip()
        docs.append({"id": path.stem, "file": path.name, "title": title, "content": text})
    return docs


def index_body() -> dict[str, object]:
    return {"name": INDEX, "fields": [
        {"name": "id", "type": "Edm.String", "key": True, "filterable": True},
        {"name": "file", "type": "Edm.String", "filterable": True, "retrievable": True},
        {"name": "title", "type": "Edm.String", "searchable": True, "retrievable": True},
        {"name": "content", "type": "Edm.String", "searchable": True, "retrievable": True},
    ], "semantic": {"defaultConfiguration": SEMANTIC, "configurations": [
        {"name": SEMANTIC, "prioritizedFields": {
            "titleField": {"fieldName": "title"},
            "prioritizedContentFields": [{"fieldName": "content"}]}}]}}


def source_body() -> dict[str, object]:
    return {"name": SOURCE, "kind": "searchIndex", "description": "Thalam's written rules.",
            "searchIndexParameters": {
                "searchIndexName": INDEX, "semanticConfigurationName": SEMANTIC,
                "sourceDataFields": [{"name": "id"}, {"name": "file"}, {"name": "title"},
                                     {"name": "content"}],
                "searchFields": [{"name": "title"}, {"name": "content"}]}}


def base_body() -> dict[str, object]:
    return {"name": KNOWLEDGE_BASE, "knowledgeSources": [{"name": SOURCE}],
            "retrievalReasoningEffort": {"kind": "minimal"}, "outputMode": "extractiveData"}


def _send(request: Request) -> bytes:
    with urlopen(request, timeout=60) as response:  # noqa: S310 (https checked in apply)
        body: bytes = response.read(2_000_000)
    return body


def apply(endpoint: str, admin_key: str, docs: list[dict[str, str]], send: Send = _send) -> int:
    """Make every object; returns how many calls were made."""
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".search.windows.net"):
        raise ValueError("SEARCH_ENDPOINT must be an https .search.windows.net address")
    base = f"https://{parts.hostname}"
    headers = {"api-key": admin_key, "Content-Type": "application/json",
               "Accept": "application/json"}
    version = f"api-version={API_VERSION}"
    steps = [
        ("PUT", f"{base}/indexes('{INDEX}')?{version}", index_body()),
        ("POST", f"{base}/indexes('{INDEX}')/docs/index?{version}",
         {"value": [{"@search.action": "mergeOrUpload", **d} for d in docs]}),
        ("PUT", f"{base}/knowledgesources('{SOURCE}')?{version}", source_body()),
        ("PUT", f"{base}/knowledgebases('{KNOWLEDGE_BASE}')?{version}", base_body()),
    ]
    for method, url, body in steps:
        send(Request(url, data=json.dumps(body).encode(), method=method, headers=headers))
    return len(steps)


def main() -> int:
    try:
        calls = apply(setting("SEARCH_ENDPOINT"), setting("SEARCH_ADMIN_KEY"), documents())
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)")
        return 2
    except (OSError, HTTPException, ValueError) as exc:  # not printed in full: can hold the address
        print(f"Foundry IQ did not take it: {type(exc).__name__}")
        return 1
    print(f"knowledge base ready: {len(documents())} documents, {calls} calls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
