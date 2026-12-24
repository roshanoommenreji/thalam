"""audit_event.ms (how long a turn took) and alert_state (what the app alerts have said).

`ms` is null for rows written before this migration, so an old row reads as unknown and never as
zero (SPEC-019-R1). `alert_state` has one row per alert rule, plus a `heartbeat` row the alert loop
touches every round; the approver is the only role that writes it (SPEC-019-R3, R5).

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("audit_event", sa.Column("ms", sa.Integer(), nullable=True))
    op.create_check_constraint(op.f("ck_audit_event_ms"), "audit_event",
                               "ms IS NULL OR ms >= 0")
    op.create_table(
        "alert_state",
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("firing", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("rule", name=op.f("pk_alert_state")),
        sa.CheckConstraint("rule IN ('failure', 'refusals', 'dropped', 'slow', 'heartbeat')",
                           name=op.f("ck_alert_state_rule")),
    )


def downgrade() -> None:
    op.drop_table("alert_state")
    op.drop_constraint(op.f("ck_audit_event_ms"), "audit_event", type_="check")
    op.drop_column("audit_event", "ms")
