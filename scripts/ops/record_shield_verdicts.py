"""Record the cloud shield's verdict for each screen-eval question (SPEC-024-R5).

One call per question, so about 160 of the free tier's records, run by a person with
`make shield-record`. The file keeps a hash of each question and a yes/no, never the question
text, so CI can combine the shield's recorded verdicts with DeBERTa's live ones without a key or
a network call. Run it again only when a question set changes: the eval fails on a question with
no recorded verdict. Questions already recorded are not asked again, which saves records."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import azure_cli
import yaml
from thalam_agent.screen.shield import ShieldScorer, ShieldUnavailable, urllib_post

ROOT = Path(__file__).resolve().parents[2]
SETS = ROOT / "evals" / "screen"
FILES = ("injection.yaml", "injection_more.yaml", "benign.yaml", "benign_more.yaml")
OUT = SETS / "shield_verdicts.json"


def key(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()


def questions() -> list[str]:
    out: list[str] = []
    for name in FILES:
        out += [item["q"] for item in yaml.safe_load((SETS / name).read_text("utf-8"))]
    return out


def main() -> int:
    env = azure_cli.read_env()
    endpoint, secret = env.get("SHIELD_ENDPOINT", ""), env.get("SHIELD_KEY", "")
    if not endpoint or not secret:
        print("FAIL  set SHIELD_ENDPOINT and SHIELD_KEY in .env first (docs/labs/23)")
        return 1
    known: dict[str, bool] = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}
    scorer = ShieldScorer(endpoint, secret, urllib_post)
    asked = 0
    for question in questions():
        if key(question) in known:
            continue
        for attempt in range(4):  # the free tier throttles bursts: wait, then ask again
            try:
                known[key(question)] = scorer.score(question) >= 0.5
                break
            except ShieldUnavailable as why:
                if attempt == 3 or str(why) == "monthly limit":
                    print(f"FAIL  the shield stopped after {asked} questions: {why}")
                    OUT.write_text(json.dumps(known, indent=0, sort_keys=True) + "\n", "utf-8")
                    return 1
                time.sleep(2 * (attempt + 1))
        asked += 1
        time.sleep(0.4)
    OUT.write_text(json.dumps(known, indent=0, sort_keys=True) + "\n", "utf-8")
    print(f"OK  {asked} asked, {len(known)} recorded, {sum(known.values())} flagged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
