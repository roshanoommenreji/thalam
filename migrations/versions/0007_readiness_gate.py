"""check_run, check_result, release_evidence and what a go / no-go proposal needs (SPEC-009-R1).

Three append-only tables, a nullable `check_run_id` on `proposal` (required for the two new kinds,
forbidden for `release_records`) and one more word an execution step may be.

The run table is `check_run`, not `check`: `check` is a reserved word in SQL.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

NAMES = ("ci_green", "scope_done", "scan_no_critical", "image_signed", "sbom_present",
         "upstream_ready", "change_approved", "in_window", "not_frozen", "rollback_plan",
         "order_ok", "window_overlap")
NAME_LIST = ", ".join(f"'{n}'" for n in NAMES)
EVIDENCE_KINDS = "kind IN ('ci', 'scan', 'image', 'sbom', 'rollback')"
POINTER = "'^[A-Za-z0-9._@:#-]{0,60}$'"  # a Jira key, a change number, a run id: never prose

OLD_KINDS = "kind IN ('release_records')"
NEW_KINDS = "kind IN ('release_records', 'release_go', 'release_no_go')"
OLD_STEPS = "step IN ('jira.create_version', 'servicenow.create_change')"
NEW_STEPS = "step IN ('jira.create_version', 'servicenow.create_change', 'go.record')"


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.Integer(), sa.Identity(), nullable=False)


def _at() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        "check_run",
        _id(),
        _at(),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.CheckConstraint("verdict IN ('go', 'no-go')", name=op.f("ck_check_run_verdict")),
        sa.CheckConstraint("source IN ('seeded', 'live')", name=op.f("ck_check_run_source")),
        sa.ForeignKeyConstraint(["release_id"], ["release.id"],
                                name=op.f("fk_check_run_release_id_release")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_check_run")),
    )
    op.create_index("ix_check_run_release_id", "check_run", ["release_id", "at"])
    op.create_table(
        "check_result",
        _id(),
        sa.Column("check_run_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.CheckConstraint(f"name IN ({NAME_LIST})", name=op.f("ck_check_result_name")),
        sa.CheckConstraint("severity IN ('blocking', 'advisory')",
                           name=op.f("ck_check_result_severity")),
        sa.CheckConstraint("result IN ('pass', 'fail', 'unknown')",
                           name=op.f("ck_check_result_result")),
        sa.CheckConstraint("reason ~ '^[a-z_]{1,40}$'", name=op.f("ck_check_result_reason")),
        sa.CheckConstraint(f"evidence ~ {POINTER}", name=op.f("ck_check_result_evidence")),
        sa.ForeignKeyConstraint(["check_run_id"], ["check_run.id"],
                                name=op.f("fk_check_result_check_run_id_check_run")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_check_result")),
        sa.UniqueConstraint("check_run_id", "name", name=op.f("uq_check_result_check_run_id_name")),
    )
    op.create_table(
        "release_evidence",
        _id(),
        _at(),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.CheckConstraint(EVIDENCE_KINDS, name=op.f("ck_release_evidence_kind")),
        sa.CheckConstraint("value ~ '^[a-z0-9_.-]{1,40}$'", name=op.f("ck_release_evidence_value")),
        sa.CheckConstraint(f"ref ~ {POINTER}", name=op.f("ck_release_evidence_ref")),
        sa.ForeignKeyConstraint(["release_id"], ["release.id"],
                                name=op.f("fk_release_evidence_release_id_release")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_evidence")),
    )
    op.create_index("ix_release_evidence_release_id", "release_evidence",
                    ["release_id", "kind", "at"])

    op.add_column("proposal", sa.Column("check_run_id", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_proposal_check_run_id_check_run"), "proposal", "check_run",
                          ["check_run_id"], ["id"])
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", NEW_KINDS)
    op.create_check_constraint(op.f("ck_proposal_check_run_id"), "proposal",
                               "(kind = 'release_records') = (check_run_id IS NULL)")
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", NEW_STEPS)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", OLD_STEPS)
    op.drop_constraint(op.f("ck_proposal_check_run_id"), "proposal", type_="check")
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", OLD_KINDS)
    op.drop_constraint(op.f("fk_proposal_check_run_id_check_run"), "proposal", type_="foreignkey")
    op.drop_column("proposal", "check_run_id")
    op.drop_table("release_evidence")
    op.drop_table("check_result")
    op.drop_table("check_run")
