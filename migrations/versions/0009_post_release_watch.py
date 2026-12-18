"""deployment, watch_run, watch_signal and what a close proposal needs (SPEC-011-R6).

Three append-only tables, `release_event.source` (so `make load` can tell its own history from the
events a deploy or the executor writes), a `watch_run_id` on `proposal` (required for the two close
kinds, forbidden for the others) and three more words an execution step may be.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

OLD_KINDS = "kind IN ('release_records', 'release_go', 'release_no_go')"
NEW_KINDS = ("kind IN ('release_records', 'release_go', 'release_no_go', 'release_close',"
             " 'release_close_issues')")
OLD_STEPS = "step IN ('jira.create_version', 'servicenow.create_change', 'go.record')"
NEW_STEPS = ("step IN ('jira.create_version', 'servicenow.create_change', 'go.record',"
             " 'jira.release_version', 'servicenow.close_change', 'rollback.recommend')")
OLD_RUN = "(kind = 'release_records') = (check_run_id IS NULL)"
NEW_RUN = "(kind IN ('release_go', 'release_no_go')) = (check_run_id IS NOT NULL)"
WATCH_RUN = "(kind IN ('release_close', 'release_close_issues')) = (watch_run_id IS NOT NULL)"


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.Integer(), sa.Identity(), nullable=False)


def _at() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def upgrade() -> None:
    op.add_column("release_event", sa.Column("source", sa.Text(), server_default="files",
                                             nullable=False))
    op.create_check_constraint(op.f("ck_release_event_source"), "release_event",
                               "source IN ('files', 'runtime')")
    op.create_table(
        "deployment",
        _id(),
        _at(),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("deployed_by", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["release_id"], ["release.id"],
                                name=op.f("fk_deployment_release_id_release")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment")),
    )
    op.create_index("ix_deployment_release_id", "deployment", ["release_id", "at"])
    op.create_table(
        "watch_run",
        _id(),
        _at(),
        sa.Column("deployment_id", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("window_minutes", sa.Integer(), nullable=False),
        sa.CheckConstraint("verdict IN ('healthy', 'degraded', 'unknown')",
                           name=op.f("ck_watch_run_verdict")),
        sa.CheckConstraint("window_minutes BETWEEN 2 AND 1440",
                           name=op.f("ck_watch_run_window_minutes")),
        sa.ForeignKeyConstraint(["deployment_id"], ["deployment.id"],
                                name=op.f("fk_watch_run_deployment_id_deployment")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watch_run")),
    )
    op.create_index("ix_watch_run_deployment_id", "watch_run", ["deployment_id", "at"])
    op.create_table(
        "watch_signal",
        _id(),
        sa.Column("watch_run_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("baseline", sa.Double(), nullable=True),
        sa.Column("observed", sa.Double(), nullable=True),
        sa.Column("result", sa.Text(), nullable=False),
        sa.CheckConstraint("name IN ('errors', 'latency', 'traffic', 'saturation')",
                           name=op.f("ck_watch_signal_name")),
        sa.CheckConstraint("result IN ('pass', 'fail', 'unknown')",
                           name=op.f("ck_watch_signal_result")),
        sa.ForeignKeyConstraint(["watch_run_id"], ["watch_run.id"],
                                name=op.f("fk_watch_signal_watch_run_id_watch_run")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watch_signal")),
        sa.UniqueConstraint("watch_run_id", "name",
                            name=op.f("uq_watch_signal_watch_run_id_name")),
    )

    op.add_column("proposal", sa.Column("watch_run_id", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_proposal_watch_run_id_watch_run"), "proposal", "watch_run",
                          ["watch_run_id"], ["id"])
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", NEW_KINDS)
    op.drop_constraint(op.f("ck_proposal_check_run_id"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_check_run_id"), "proposal", NEW_RUN)
    op.create_check_constraint(op.f("ck_proposal_watch_run_id"), "proposal", WATCH_RUN)
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", NEW_STEPS)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_execution_step"), "execution", type_="check")
    op.create_check_constraint(op.f("ck_execution_step"), "execution", OLD_STEPS)
    op.drop_constraint(op.f("ck_proposal_watch_run_id"), "proposal", type_="check")
    op.drop_constraint(op.f("ck_proposal_check_run_id"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_check_run_id"), "proposal", OLD_RUN)
    op.drop_constraint(op.f("ck_proposal_kind"), "proposal", type_="check")
    op.create_check_constraint(op.f("ck_proposal_kind"), "proposal", OLD_KINDS)
    op.drop_constraint(op.f("fk_proposal_watch_run_id_watch_run"), "proposal", type_="foreignkey")
    op.drop_column("proposal", "watch_run_id")
    op.drop_table("watch_signal")
    op.drop_table("watch_run")
    op.drop_table("deployment")
    op.drop_constraint(op.f("ck_release_event_source"), "release_event", type_="check")
    op.drop_column("release_event", "source")
