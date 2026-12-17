"""approval_notice: what the approver has said in Slack, one row each (SPEC-008-R1).

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

KINDS = "kind IN ('card', 'reminder', 'escalation', 'expired', 'final')"
CHANNEL = "channel ~ '^[A-Z0-9]{1,20}$'"
STAMP = "message_ts ~ '^[0-9]{1,12}[.][0-9]{1,8}$'"


def upgrade() -> None:
    op.create_table(
        "approval_notice",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("proposal_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("message_ts", sa.Text(), nullable=False),
        sa.CheckConstraint(KINDS, name=op.f("ck_approval_notice_kind")),
        sa.CheckConstraint(CHANNEL, name=op.f("ck_approval_notice_channel")),
        sa.CheckConstraint(STAMP, name=op.f("ck_approval_notice_message_ts")),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposal.id"],
                                name=op.f("fk_approval_notice_proposal_id_proposal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_notice")),
        # At most one of each kind per proposal: a restart cannot send a second card or reminder.
        sa.UniqueConstraint("proposal_id", "kind",
                            name=op.f("uq_approval_notice_proposal_id_kind")),
    )


def downgrade() -> None:
    op.drop_table("approval_notice")
