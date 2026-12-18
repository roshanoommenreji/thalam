"""Ask the policy (SPEC-007-R4, R5): `opa eval` on the one file, policy/policy.rego.

The agent calls this when it files a proposal; the executor calls it again before every step, with
the graph as it is then. Both reach the same function, so there is one policy and one way to read
its answer. Kaval ADR-0017 embeds OPA the same way: the real engine as a subprocess, not a Python
imitation of the rules.

It fails closed. If `opa` is missing, slow, or answers anything but a well-formed `ask` or `never`,
the verdict is `never` with the reason `unavailable`: a broken policy must stop actions, not allow
them. There is no `auto`, and the verdict type cannot hold one.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parents[3]
POLICY = ROOT / "policy" / "policy.rego"
QUERY = "data.thalam.policy.decision"
TIMEOUT_SECONDS = 10

Run = Callable[[str], str]  # the input document as JSON in, OPA's raw answer out


class Verdict(BaseModel):
    """The policy's answer. `class` is a Python keyword, so the field is `klass`."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)
    klass: Literal["ask", "never"] = Field(alias="class")
    reason: Literal["", "unknown", "freeze", "state_final", "no_post_release_check",
                    "check_blocking", "check_stale", "unavailable", "not_verifying",
                    "watch_not_healthy", "watch_not_degraded", "watch_stale"]

    @property
    def allowed_to_ask(self) -> bool:
        return self.klass == "ask"


UNAVAILABLE = Verdict(klass="never", reason="unavailable")


def opa_binary() -> str | None:
    """The pinned binary that `make opa-install` fetched, else an `opa` on the PATH."""
    for name in ("opa.exe", "opa"):
        pinned = ROOT / ".tools" / name
        if pinned.is_file():
            return str(pinned)
    return shutil.which("opa")


def _run_opa(document: str) -> str:
    binary = opa_binary()
    if binary is None:
        raise FileNotFoundError("opa")
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell, input on stdin only
        [binary, "eval", "-I", "-d", str(POLICY), "--format", "raw", QUERY],
        input=document, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False)
    if done.returncode != 0:
        raise RuntimeError("opa exited with an error")  # its stderr is never passed on
    return done.stdout


@dataclass(frozen=True)
class CheckInput:
    """What a `go.record` step cites (SPEC-009-R9): what is being recorded, what the readiness
    run said, and whether the run was young enough when the proposal was filed."""

    call: str  # "go" | "no-go"
    verdict: str  # the run's own verdict
    fresh: bool


@dataclass(frozen=True)
class WatchInput:
    """What a close step cites (SPEC-011-R8): the watch run's verdict, and whether it was young
    enough when this is asked."""

    verdict: str  # "healthy" | "degraded" | "unknown"
    fresh: bool


def classify(step: str, state: str, in_freeze: bool, *, outcome: str | None = None,
             post_release_check: bool | None = None, check: CheckInput | None = None,
             watch: WatchInput | None = None, run: Run = _run_opa) -> Verdict:
    """The class of one step for one release, as the graph shows it now."""
    document: dict[str, object] = {"step": step,
                                   "release": {"state": state, "in_freeze": in_freeze}}
    if check is not None:
        document["check"] = {"call": check.call, "verdict": check.verdict, "fresh": check.fresh}
    if watch is not None:
        document["watch"] = {"verdict": watch.verdict, "fresh": watch.fresh}
    if outcome is not None:
        document["outcome"] = outcome
    if post_release_check is not None:
        document["post_release_check"] = post_release_check
    try:
        return Verdict.model_validate_json(run(json.dumps(document)))
    except (OSError, subprocess.SubprocessError, RuntimeError, ValidationError, ValueError):
        return UNAVAILABLE
