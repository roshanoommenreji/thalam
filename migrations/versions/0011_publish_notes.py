"""What a publish-notes proposal needs (SPEC-023-R1).

A `notes_id` and a `notes_hash` on `proposal` (both required for the `publish_notes` kind,
forbidden for the others) and
one more word an execution step may be. No new table: the draft it names is a `release_notes` row,
which is never edited.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

OLD_KINDS = ("kind IN ('release_records', 'release_go', 'release_no_go', 'release_close',"
             " 'release_close_issues')")
NEW_KINDS = ("kind IN ('release_records', 'release_go', 'release_no_go', 'release_close',"
             " 'release_close_issues', 'publish_notes')")
OLD_STEPS = ("step IN ('jira.create_version', 'servicenow.create_change', 'go.record',"
             " 'jira.release_version', 'servicenow.close_change', 'rollback.recommend')")
NEW_STEPS = ("step IN ('jira.create_version', 'servicenow.create_change', 'go.record',"
             " 'jira.release_version', 'servicenow.close_change', 'rollback.recommend',"
             " 'jira.publish_notes')")
NOTES = "(kind = 'publish_notes') = (notes_id IS NOT NULL)"
HASH = ("(kind = 'publish_notes') = (notes_hash IS NOT NULL)")
HASH_SHAPE = "notes_hash IS NULL OR notes_hash ~ '^[0-9a-f]{64}$'"


def upgrade() -> None:
    op.add_column("proposal", sa.Column("notes_id", sa.Integer(), nullable=True))
    op.add_column("proposal", sa.Column("notes_hash", sa.Text(), nullable=True))
    op.create_foreign_key(op.f("fk_proposal_notes_id_release_notes"), "proposal", "release_notes",
                          ["notes_id"], ["id"])
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", NEW_KINDS)
    op.create_check_constraint(op.f("ck_proposal_notes_id"), "proposal", NOTES)
    op.create_check_constraint(op.f("ck_proposal_notes_hash"), "proposal", HASH)
    op.create_check_constraint(op.f("ck_proposal_notes_hash_shape"), "proposal", HASH_SHAPE)
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", NEW_STEPS)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", OLD_STEPS)
    op.drop_constraint(op.f("ck_proposal_notes_hash_shape"), "proposal", type_="check")
    op.drop_constraint(op.f("ck_proposal_notes_hash"), "proposal", type_="check")
    op.drop_constraint(op.f("ck_proposal_notes_id"), "proposal", type_="check")
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", OLD_KINDS)
    op.drop_constraint(op.f("fk_proposal_notes_id_release_notes"), "proposal", type_="foreignkey")
    op.drop_column("proposal", "notes_hash")
    op.drop_column("proposal", "notes_id")
