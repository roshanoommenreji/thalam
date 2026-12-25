"""The release graph's seven tables (SPEC-002-R2), and the chat agent's two (SPEC-003, SPEC-004).

Two kinds, and scripts/ops/db-roles.sql holds each to its kind with grants (R3):
- mirrors of a source file: component, dependency, release_item, calendar_window. The loader
  makes them match the files on every load; a component that leaves the catalog is retired, never
  deleted, so its old releases keep their link.
- written once: release, release_need, release_event. Nothing UPDATEs or DELETEs them; a state
  change or a re-plan is a new release_event row (Kaval's append-only spine, ADR-0002).
- also written once, by another role: audit_event, one row per chat turn. thalam_agent may INSERT
  it and nothing else, and cannot read it back (SPEC-003-R10, R11).
- also written once, by the same role: model_call, one row per model call. Unlike the audit rows
  thalam_agent may read these back, because the monthly cost cap is a sum over them. They hold
  numbers and names from our own vocabulary and no free text (SPEC-004-R1).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from thalam_shared.lifecycle import STATES, Event

STATE_LIST = ", ".join(f"'{s}'" for s in STATES)
NAMES = {
    "pk": "pk_%(table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMES)


class Component(Base):
    __tablename__ = "component"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    owner: Mapped[str] = mapped_column(Text)  # a Backstage Group's name
    type: Mapped[str] = mapped_column(Text)
    lifecycle: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)  # untrusted text, capped; never printed
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Dependency(Base):
    __tablename__ = "dependency"
    __table_args__ = (CheckConstraint("src_id <> dst_id", name="not_self"),)
    src_id: Mapped[int] = mapped_column(ForeignKey("component.id"), primary_key=True)
    dst_id: Mapped[int] = mapped_column(ForeignKey("component.id"), primary_key=True)


class Release(Base):
    __tablename__ = "release"
    __table_args__ = (
        UniqueConstraint("component_id", "version"),
        CheckConstraint(r"version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'", name="version"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    component_id: Mapped[int] = mapped_column(ForeignKey("component.id"))
    version: Mapped[str] = mapped_column(Text)
    jira_version_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReleaseNeed(Base):
    __tablename__ = "release_need"
    __table_args__ = (UniqueConstraint("release_id", "component_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    component_id: Mapped[int] = mapped_column(ForeignKey("component.id"))
    spec: Mapped[str] = mapped_column(Text)  # a version range such as ">=1.8.0,<2"


class ReleaseEvent(Base):
    __tablename__ = "release_event"
    __table_args__ = (
        UniqueConstraint("release_id", "at"),
        CheckConstraint("kind IN ('state', 'replan')", name="kind"),
        CheckConstraint(f"state IS NULL OR state IN ({STATE_LIST})", name="state"),
        CheckConstraint(
            "(kind = 'state' AND state IS NOT NULL"
            " AND (state = 'planned') = (window_start IS NOT NULL))"
            " OR (kind = 'replan' AND state IS NULL AND window_start IS NOT NULL)",
            name="shape",
        ),
        CheckConstraint(
            "(window_start IS NULL) = (window_end IS NULL)"
            " AND (window_end IS NULL OR window_end >= window_start)",
            name="window",
        ),
        CheckConstraint("source IN ('files', 'runtime')", name="source"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    window_start: Mapped[date | None] = mapped_column(Date)
    window_end: Mapped[date | None] = mapped_column(Date)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # `files`: from the company folder, and `make load` compares it. `runtime`: a deploy or the
    # executor wrote it (SPEC-011), so the loader leaves it alone.
    source: Mapped[str] = mapped_column(Text, server_default="files")

    def as_event(self) -> Event:
        window = None
        if self.window_start is not None and self.window_end is not None:
            window = (self.window_start, self.window_end)
        return Event(self.kind, self.at, self.state, window)

    @classmethod
    def from_event(cls, release_id: int, event: Event) -> ReleaseEvent:
        start, end = event.window if event.window is not None else (None, None)
        return cls(release_id=release_id, kind=event.kind, state=event.state,
                   window_start=start, window_end=end, at=event.at)


class ReleaseItem(Base):
    __tablename__ = "release_item"
    __table_args__ = (UniqueConstraint("release_id", "jira_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    jira_key: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)  # untrusted text, capped at 255; never printed
    status: Mapped[str] = mapped_column(Text)


class CalendarWindow(Base):
    __tablename__ = "calendar_window"
    __table_args__ = (
        CheckConstraint("kind IN ('freeze', 'blackout')", name="kind"),
        CheckConstraint("ends >= starts", name="order"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(Text)
    starts: Mapped[date] = mapped_column(Date)
    ends: Mapped[date] = mapped_column(Date)


class AuditEvent(Base):
    """One row per chat turn (SPEC-003-R11). Written by thalam_agent, which cannot read it back."""

    __tablename__ = "audit_event"
    __table_args__ = (
        CheckConstraint("outcome IN ('answered', 'refused', 'unavailable')", name="outcome"),
        CheckConstraint("ms IS NULL OR ms >= 0", name="ms"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(Text)
    thread: Mapped[str] = mapped_column(Text)
    question: Mapped[str] = mapped_column(Text)  # untrusted, flattened and capped
    lookup: Mapped[str] = mapped_column(Text)
    component: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    # each input-screen layer's verdict: names, scores and counts, never a value (SPEC-005-R9)
    screen: Mapped[str] = mapped_column(Text, server_default="")
    ms: Mapped[int | None] = mapped_column(Integer)  # how long the turn took; null = unknown


class ModelCall(Base):
    """One row per model call, local or hosted (SPEC-004-R1). The cost cap reads these back."""

    __tablename__ = "model_call"
    __table_args__ = (
        CheckConstraint("purpose IN ('pick', 'phrase')", name="purpose"),
        CheckConstraint("provider IN ('local', 'hosted')", name="provider"),
        CheckConstraint("outcome IN ('ok', 'failed', 'skipped')", name="outcome"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    thread: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column()
    tokens_out: Mapped[int] = mapped_column()
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    latency_ms: Mapped[int] = mapped_column()
    outcome: Mapped[str] = mapped_column(Text)  # ok | failed | skipped
    detail: Mapped[str] = mapped_column(Text)  # a short reason from our own vocabulary


# The proposal chain (SPEC-007-R1). Every table is append-only: no role holds UPDATE or DELETE, so
# a proposal's state is read from which later rows exist, never from a field that changes.
COMPONENT_CHECK = "component ~ '^[a-z0-9-]{1,40}$'"
VERSION_CHECK = "version ~ '^[0-9]{1,9}[.][0-9]{1,9}[.][0-9]{1,9}$'"


class Proposal(Base):
    """What the agent asks to have done. Built entirely in code from two validated fields."""

    __tablename__ = "proposal"
    __table_args__ = (
        CheckConstraint("kind IN ('release_records', 'release_go', 'release_no_go',"
                        " 'release_close', 'release_close_issues', 'publish_notes')", name="kind"),
        CheckConstraint(COMPONENT_CHECK, name="component"),
        CheckConstraint(VERSION_CHECK, name="version"),
        CheckConstraint("policy_class IN ('ask', 'never')", name="policy_class"),
        CheckConstraint("status IN ('pending', 'refused')", name="status"),
        # `never` is filed already refused and nothing else is: one rule, enforced twice
        CheckConstraint("(policy_class = 'never') = (status = 'refused')", name="class_status"),
        # a go or no-go cites the readiness run it rests on; release records cite none (SPEC-009-R1)
        CheckConstraint("(kind IN ('release_go', 'release_no_go')) = (check_run_id IS NOT NULL)",
                        name="check_run_id"),
        # a close cites the watch run it rests on, and nothing else does (SPEC-011-R7)
        CheckConstraint("(kind IN ('release_close', 'release_close_issues'))"
                        " = (watch_run_id IS NOT NULL)", name="watch_run_id"),
        # a publish names the notes draft it rests on, and nothing else does (SPEC-023-R1)
        CheckConstraint("(kind = 'publish_notes') = (notes_id IS NOT NULL)", name="notes_id"),
        CheckConstraint("(kind = 'publish_notes') = (notes_hash IS NOT NULL)", name="notes_hash"),
        CheckConstraint("notes_hash IS NULL OR notes_hash ~ '^[0-9a-f]{64}$'",
                        name="notes_hash_shape"),
        Index("ix_proposal_idempotency_key", "idempotency_key", "at"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(Text)
    component: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)  # <kind>:<component>@<version>
    filed_by: Mapped[str] = mapped_column(Text)
    thread: Mapped[str] = mapped_column(Text)
    policy_class: Mapped[str] = mapped_column(Text)  # ask | never; there is no auto
    reason: Mapped[str] = mapped_column(Text)  # the policy's word, from our own vocabulary
    status: Mapped[str] = mapped_column(Text)  # pending | refused
    check_run_id: Mapped[int | None] = mapped_column(ForeignKey("check_run.id"))
    watch_run_id: Mapped[int | None] = mapped_column(ForeignKey("watch_run.id"))
    notes_id: Mapped[int | None] = mapped_column(ForeignKey("release_notes.id"))
    notes_hash: Mapped[str | None] = mapped_column(Text)


class Decision(Base):
    """A person's yes or no. One per proposal: the unique key refuses a second."""

    __tablename__ = "decision"
    __table_args__ = (
        CheckConstraint("verdict IN ('approve', 'deny')", name="verdict"),
        CheckConstraint("char_length(reason) <= 200", name="reason"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposal.id"), unique=True)
    verdict: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)  # flattened and capped at 200 characters


class Execution(Base):
    """One step the executor took (or, in dry-run, would have taken)."""

    __tablename__ = "execution"
    __table_args__ = (
        CheckConstraint(
            "step IN ('jira.create_version', 'servicenow.create_change', 'go.record',"
            " 'jira.release_version', 'servicenow.close_change', 'rollback.recommend',"
            " 'jira.publish_notes')",
            name="step"),
        CheckConstraint("result IN ('done', 'already_done', 'would_do', 'failed')",
                        name="result"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposal.id"))
    step: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)  # a short word from our own vocabulary


class Outcome(Base):
    """A proposal's final result. One per proposal."""

    __tablename__ = "outcome"
    __table_args__ = (
        CheckConstraint(
            "result IN ('done', 'partial', 'failed', 'denied', 'expired', 'refused')",
            name="result"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposal.id"), unique=True)
    result: Mapped[str] = mapped_column(Text)


class ApprovalNotice(Base):
    """One thing the approver said in Slack about a proposal (SPEC-008-R1). At most one of each
    kind per proposal, so a restart cannot send a second card, reminder or louder message."""

    __tablename__ = "approval_notice"
    __table_args__ = (
        CheckConstraint("kind IN ('card', 'reminder', 'escalation', 'expired', 'final')",
                        name="kind"),
        CheckConstraint("channel ~ '^[A-Z0-9]{1,20}$'", name="channel"),
        CheckConstraint("message_ts ~ '^[0-9]{1,12}[.][0-9]{1,8}$'", name="message_ts"),
        UniqueConstraint("proposal_id", "kind"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposal.id"))
    kind: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    message_ts: Mapped[str] = mapped_column(Text)


CHECK_NAMES = ("ci_green", "scope_done", "scan_no_critical", "image_signed", "sbom_present",
               "upstream_ready", "change_approved", "in_window", "not_frozen", "rollback_plan",
               "order_ok", "window_overlap")
POINTER = "'^[A-Za-z0-9._@:#-]{0,60}$'"  # a Jira key, a change number, a run id: never prose


class CheckRun(Base):
    """One run of the readiness gate for one release (SPEC-009-R1). A new run is a new row."""

    __tablename__ = "check_run"
    __table_args__ = (
        CheckConstraint("verdict IN ('go', 'no-go')", name="verdict"),
        CheckConstraint("source IN ('seeded', 'live')", name="source"),
        Index("ix_check_run_release_id", "release_id", "at"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    verdict: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)  # whether the evidence was seeded or from a real feed
    requested_by: Mapped[str] = mapped_column(Text)


class CheckResult(Base):
    """One check's answer inside a run: a fixed reason word and a pointer, never prose."""

    __tablename__ = "check_result"
    __table_args__ = (
        CheckConstraint("name IN (" + ", ".join(f"'{n}'" for n in CHECK_NAMES) + ")", name="name"),
        CheckConstraint("severity IN ('blocking', 'advisory')", name="severity"),
        CheckConstraint("result IN ('pass', 'fail', 'unknown')", name="result"),
        CheckConstraint("reason ~ '^[a-z_]{1,40}$'", name="reason"),
        CheckConstraint(f"evidence ~ {POINTER}", name="evidence"),
        UniqueConstraint("check_run_id", "name"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    check_run_id: Mapped[int] = mapped_column(ForeignKey("check_run.id"))
    name: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)


class ReleaseEvidence(Base):
    """What CI, a scanner, a registry or a rollback plan says about a release. Seeded until a real
    adapter replaces it (SPEC-009 question 1)."""

    __tablename__ = "release_evidence"
    __table_args__ = (
        CheckConstraint("kind IN ('ci', 'scan', 'image', 'sbom', 'rollback')", name="kind"),
        CheckConstraint("value ~ '^[a-z0-9_.-]{1,40}$'", name="value"),
        CheckConstraint(f"ref ~ {POINTER}", name="ref"),
        Index("ix_release_evidence_release_id", "release_id", "kind", "at"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    kind: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    ref: Mapped[str] = mapped_column(Text)


# What a note line may cite: a Jira issue, a pull request, or a readiness run (CAB summary).
FACT_ID = "'^(jira:[A-Z][A-Z0-9]+-[0-9]+|pr:[a-z0-9-]+#[0-9]+|check:([0-9]+|none))$'"


class ReleaseFact(Base):
    """A merged pull request behind a release. Seeded until a real Git adapter replaces it
    (SPEC-010 question 1). The Jira side of a release is `release_item`."""

    __tablename__ = "release_fact"
    __table_args__ = (
        CheckConstraint("kind IN ('pr')", name="kind"),
        CheckConstraint("ref ~ '^[a-z0-9-]+#[0-9]+$'", name="ref"),
        CheckConstraint("length(title) <= 120", name="title"),
        CheckConstraint("status IN ('merged')", name="status"),
        Index("ix_release_fact_release_id", "release_id", "ref"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    kind: Mapped[str] = mapped_column(Text)
    ref: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)  # untrusted text, capped; never copied unchecked
    status: Mapped[str] = mapped_column(Text)
    internal: Mapped[bool] = mapped_column(Boolean)


class ReleaseNotes(Base):
    """One draft of a release's notes (SPEC-010-R9). A new draft is a new row."""

    __tablename__ = "release_notes"
    __table_args__ = (
        CheckConstraint("source_jira IN ('live', 'stored', 'none')", name="source_jira"),
        CheckConstraint("source_prs IN ('seeded', 'none')", name="source_prs"),
        CheckConstraint("drafted_by IN ('model', 'template')", name="drafted_by"),
        CheckConstraint("lines_total >= 0 AND lines_fallback >= 0"
                        " AND lines_fallback <= lines_total", name="counts"),
        Index("ix_release_notes_release_id", "release_id", "at"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    source_jira: Mapped[str] = mapped_column(Text)
    source_prs: Mapped[str] = mapped_column(Text)
    drafted_by: Mapped[str] = mapped_column(Text)
    lines_total: Mapped[int] = mapped_column(Integer)
    lines_fallback: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[str] = mapped_column(Text)


class ReleaseNoteLine(Base):
    """One line of one audience's rendering. `fallback` means a template replaced the model."""

    __tablename__ = "release_note_line"
    __table_args__ = (
        CheckConstraint("audience IN ('engineering', 'customer', 'cab')", name="audience"),
        CheckConstraint("length(text) BETWEEN 1 AND 400", name="text"),
        UniqueConstraint("notes_id", "audience", "position"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    notes_id: Mapped[int] = mapped_column(ForeignKey("release_notes.id"))
    audience: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    fallback: Mapped[bool] = mapped_column(Boolean)


class ReleaseNoteCite(Base):
    """The fact a line came from. A line with no cite is never stored."""

    __tablename__ = "release_note_cite"
    __table_args__ = (
        CheckConstraint(f"fact_id ~ {FACT_ID}", name="fact_id"),
        UniqueConstraint("line_id", "fact_id"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("release_note_line.id"))
    fact_id: Mapped[str] = mapped_column(Text)


class Deployment(Base):
    """A release went out (SPEC-011-R2). `make deploy` stands in for a real pipeline."""

    __tablename__ = "deployment"
    __table_args__ = (Index("ix_deployment_release_id", "release_id", "at"),)
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    release_id: Mapped[int] = mapped_column(ForeignKey("release.id"))
    deployed_by: Mapped[str] = mapped_column(Text)


class WatchRun(Base):
    """One watch of one deployment: the verdict code reached (SPEC-011-R6)."""

    __tablename__ = "watch_run"
    __table_args__ = (
        CheckConstraint("verdict IN ('healthy', 'degraded', 'unknown')", name="verdict"),
        CheckConstraint("window_minutes BETWEEN 2 AND 1440", name="window_minutes"),
        Index("ix_watch_run_deployment_id", "deployment_id", "at"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deployment_id: Mapped[int] = mapped_column(ForeignKey("deployment.id"))
    verdict: Mapped[str] = mapped_column(Text)
    window_minutes: Mapped[int] = mapped_column(Integer)


class WatchSignal(Base):
    """One golden signal in one run: the numbers before and after, and what they mean. Numbers
    only, so no text from the watched service can be stored."""

    __tablename__ = "watch_signal"
    __table_args__ = (
        UniqueConstraint("watch_run_id", "name"),
        CheckConstraint("name IN ('errors', 'latency', 'traffic', 'saturation')", name="name"),
        CheckConstraint("result IN ('pass', 'fail', 'unknown')", name="result"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    watch_run_id: Mapped[int] = mapped_column(ForeignKey("watch_run.id"))
    name: Mapped[str] = mapped_column(Text)
    baseline: Mapped[float | None] = mapped_column(Double)
    observed: Mapped[float | None] = mapped_column(Double)
    result: Mapped[str] = mapped_column(Text)


class AlertState(Base):
    """One row per app alert rule: is it firing now? Plus `heartbeat`, touched every round
    (SPEC-019-R3, R5). Written by the approver, which already posts to Slack."""

    __tablename__ = "alert_state"
    __table_args__ = (
        CheckConstraint("rule IN ('failure', 'refusals', 'dropped', 'slow', 'heartbeat')",
                        name="rule"),
    )
    rule: Mapped[str] = mapped_column(Text, primary_key=True)
    firing: Mapped[bool] = mapped_column(Boolean, server_default=false())
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
