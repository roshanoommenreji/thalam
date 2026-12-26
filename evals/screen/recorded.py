"""The cloud shield's verdicts, recorded once (SPEC-024-R5), as a `Scorer` the screen can use in CI.

`make shield-record` asks the real service about each eval question and saves a hash and a yes/no
in `shield_verdicts.json`. Here that file stands in for the service, so a pull request's eval needs
no key and no network, and spends none of the free tier's records. A question with no recorded
verdict raises, so the file cannot go stale unnoticed after a set is edited."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from thalam_agent.screen.shield import ShieldUnavailable

FILE = Path(__file__).parent / "shield_verdicts.json"


def key(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()


class RecordedShield:
    def __init__(self, path: Path = FILE) -> None:
        self._verdicts: dict[str, bool] = json.loads(path.read_text("utf-8"))

    def score(self, text: str) -> float:
        try:
            return 1.0 if self._verdicts[key(text)] else 0.0
        except KeyError as exc:
            raise ShieldUnavailable("no recorded verdict: run `make shield-record`") from exc
