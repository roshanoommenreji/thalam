"""One row per model call, for the cost cap and the traces (SPEC-004-R1).

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_call",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("thread", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.CheckConstraint("purpose IN ('pick', 'phrase')", name=op.f("ck_model_call_purpose")),
        sa.CheckConstraint("provider IN ('local', 'hosted')", name=op.f("ck_model_call_provider")),
        sa.CheckConstraint("outcome IN ('ok', 'failed', 'skipped')",
                           name=op.f("ck_model_call_outcome")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_call")),
    )


def downgrade() -> None:
    op.drop_table("model_call")
