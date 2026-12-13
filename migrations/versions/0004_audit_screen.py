"""audit_event.screen: each input-screen layer's verdict, as names, scores and counts (SPEC-005-R9).

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("audit_event", sa.Column("screen", sa.Text(), nullable=False,
                                           server_default=""))


def downgrade() -> None:
    op.drop_column("audit_event", "screen")
