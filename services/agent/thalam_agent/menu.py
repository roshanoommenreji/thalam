"""The only things the agent can be asked to do (SPEC-003-R2)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict


class Lookup(StrEnum):
    SHIPS_BEFORE = "ships_before"
    UPSTREAM = "upstream"
    DOWNSTREAM = "downstream"
    RELEASE_ORDER = "release_order"
    RELEASES = "releases"
    WINDOWS = "windows"
    SCOPE = "scope"
    CHANGE = "change"
    POLICY = "policy"
    PROPOSE_RELEASE = "propose_release"
    READINESS = "readiness"
    PROPOSE_GO_NO_GO = "propose_go_no_go"
    NOTES = "notes"
    WATCH = "watch"
    CALENDAR = "calendar"
    DORA = "dora"
    PROPOSE_PUBLISH_NOTES = "propose_publish_notes"
    NONE = "none"


MENU = {
    Lookup.SHIPS_BEFORE: ("what must ship before one release; what is blocking it; "
                          "its prerequisites"),
    Lookup.UPSTREAM: "what a component depends on",
    Lookup.DOWNSTREAM: "which components depend on a component",
    Lookup.RELEASE_ORDER: "a safe order for every release in flight",
    Lookup.RELEASES: "which releases are going out, on a day or in a period",
    Lookup.WINDOWS: "freeze and blackout windows",
    Lookup.SCOPE: "the Jira issues in one release and which are still open",
    Lookup.CHANGE: ("the ServiceNow change request of one release: its state, who approved it, "
                    "window, risk"),
    Lookup.POLICY: ("what the written release policies, runbooks and CAB rules say, such as how "
                    "long a rollback should take"),
    Lookup.PROPOSE_RELEASE: ("only when asked to file, raise or propose: a proposal to create one "
                             "release's Jira version and ServiceNow change, for a person to "
                             "approve; it creates nothing itself"),
    Lookup.READINESS: ("whether one release is ready or safe to go: the stored readiness report, "
                       "which checks pass or fail and how old the run is; it runs nothing"),
    Lookup.PROPOSE_GO_NO_GO: ("file a go or no-go proposal for one release from its latest "
                              "readiness run, for a person to approve; it releases nothing"),
    Lookup.NOTES: ("the stored release-notes draft of one release, for engineers, customers or "
                   "the CAB, each line with its source; it drafts nothing"),
    Lookup.WATCH: ("how one release is doing since it was deployed: healthy or degraded, errors, "
                   "latency, traffic, saturation, from the stored post-release watch; it "
                   "watches nothing"),
    Lookup.CALENDAR: ("the weekly release calendar digest, with freezes and conflicts flagged, "
                      "and the iCal feed; not a plain list of releases on one day"),
    Lookup.DORA: ("DORA's four metrics per team over the last 28 days: how often releases go out, "
                  "release lead time, change failure rate, time to restore; read from stored "
                  "history, it computes nothing new and changes nothing"),
    Lookup.NONE: "anything else",
}
# A lookup chosen by a fixed rule in pick.py, never by the model: the model's menu stays short
# (a small model confuses a 15th choice with the others), and a request to publish is an imperative
# the rule can read exactly. It is not in MENU, so the model is not offered it (SPEC-023-R1).
RULE_ONLY = {
    Lookup.PROPOSE_PUBLISH_NOTES: (
        "publish, post, put or send the release notes of one release: a proposal to write its "
        "customer notes to the Jira version, for a person to approve; it publishes nothing itself"),
}
NEEDS_RELEASE = frozenset({Lookup.SHIPS_BEFORE, Lookup.SCOPE, Lookup.CHANGE,
                           Lookup.PROPOSE_RELEASE, Lookup.READINESS, Lookup.PROPOSE_GO_NO_GO,
                           Lookup.NOTES, Lookup.WATCH, Lookup.PROPOSE_PUBLISH_NOTES})
# These act on one release, so the person must have written which one in this very question.
PROPOSALS = frozenset({Lookup.PROPOSE_RELEASE, Lookup.PROPOSE_GO_NO_GO,
                       Lookup.PROPOSE_PUBLISH_NOTES})
TAKES_COMPONENT = NEEDS_RELEASE | {Lookup.UPSTREAM, Lookup.DOWNSTREAM, Lookup.RELEASES}


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    lookup: Lookup
    component: str = ""
    version: str = ""


def schema(components: Sequence[str]) -> dict[str, Any]:
    """What Ollama constrains the reply to. The component can only be one that exists."""
    return {
        "type": "object",
        "properties": {
            "lookup": {"type": "string", "enum": [lookup.value for lookup in Lookup
                                       if lookup not in RULE_ONLY]},
            "component": {"type": "string", "enum": ["", *components]},
            "version": {"type": "string"},
        },
        "required": ["lookup", "component", "version"],
    }
