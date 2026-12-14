"""proposal, decision, execution, outcome: the append-only chain behind the executor (SPEC-007-R1).

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

COMPONENT_CHECK = "component ~ '^[a-z0-9-]{1,40}$'"
VERSION_CHECK = "version ~ '^[0-9]{1,9}[.][0-9]{1,9}[.][0-9]{1,9}$'"


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.Integer(), sa.Identity(), nullable=False)


def _at() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        "proposal",
        _id(),
        _at(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("component", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("filed_by", sa.Text(), nullable=False),
        sa.Column("thread", sa.Text(), nullable=False),
        sa.Column("policy_class", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.CheckConstraint("kind IN ('release_records')", name=op.f("ck_proposal_kind")),
        sa.CheckConstraint(COMPONENT_CHECK, name=op.f("ck_proposal_component")),
        sa.CheckConstraint(VERSION_CHECK, name=op.f("ck_proposal_version")),
        sa.CheckConstraint("policy_class IN ('ask', 'never')",
                           name=op.f("ck_proposal_policy_class")),
        sa.CheckConstraint("status IN ('pending', 'refused')", name=op.f("ck_proposal_status")),
        sa.CheckConstraint("(policy_class = 'never') = (status = 'refused')",
                           name=op.f("ck_proposal_class_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposal")),
    )
    op.create_index("ix_proposal_idempotency_key", "proposal", ["idempotency_key", "at"])
    op.create_table(
        "decision",
        _id(),
        _at(),
        sa.Column("proposal_id", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.CheckConstraint("verdict IN ('approve', 'deny')", name=op.f("ck_decision_verdict")),
        sa.CheckConstraint("char_length(reason) <= 200", name=op.f("ck_decision_reason")),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposal.id"],
                                name=op.f("fk_decision_proposal_id_proposal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision")),
        sa.UniqueConstraint("proposal_id", name=op.f("uq_decision_proposal_id")),
    )
    op.create_table(
        "execution",
        _id(),
        _at(),
        sa.Column("proposal_id", sa.Integer(), nullable=False),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.CheckConstraint("step IN ('jira.create_version', 'servicenow.create_change')",
                           name=op.f("ck_execution_step")),
        sa.CheckConstraint("result IN ('done', 'already_done', 'would_do', 'failed')",
                           name=op.f("ck_execution_result")),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposal.id"],
                                name=op.f("fk_execution_proposal_id_proposal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_execution")),
    )
    op.create_table(
        "outcome",
        _id(),
        _at(),
        sa.Column("proposal_id", sa.Integer(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "result IN ('done', 'partial', 'failed', 'denied', 'expired', 'refused', 'dry_run')",
            name=op.f("ck_outcome_result")),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposal.id"],
                                name=op.f("fk_outcome_proposal_id_proposal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outcome")),
        sa.UniqueConstraint("proposal_id", name=op.f("uq_outcome_proposal_id")),
    )


def downgrade() -> None:
    op.drop_table("outcome")
    op.drop_table("execution")
    op.drop_table("decision")
    op.drop_index("ix_proposal_idempotency_key", table_name="proposal")
    op.drop_table("proposal")
