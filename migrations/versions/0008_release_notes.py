"""release_notes, release_note_line, release_note_cite, release_fact (SPEC-010-R9).

Four append-only tables: a draft of a release's notes, its lines per audience, the fact each line
cites, and the seeded merged pull requests that are some of those facts. A line with no cite
cannot be stored: the cite table is written in the same transaction and a test refuses a bare line.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

FACT_ID = "'^(jira:[A-Z][A-Z0-9]+-[0-9]+|pr:[a-z0-9-]+#[0-9]+|check:([0-9]+|none))$'"


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.Integer(), sa.Identity(), nullable=False)


def _at() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        "release_fact",
        _id(),
        _at(),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("internal", sa.Boolean(), nullable=False),
        sa.CheckConstraint("kind IN ('pr')", name=op.f("ck_release_fact_kind")),
        sa.CheckConstraint("ref ~ '^[a-z0-9-]+#[0-9]+$'", name=op.f("ck_release_fact_ref")),
        sa.CheckConstraint("length(title) <= 120", name=op.f("ck_release_fact_title")),
        sa.CheckConstraint("status IN ('merged')", name=op.f("ck_release_fact_status")),
        sa.ForeignKeyConstraint(["release_id"], ["release.id"],
                                name=op.f("fk_release_fact_release_id_release")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_fact")),
    )
    op.create_index("ix_release_fact_release_id", "release_fact", ["release_id", "ref"])
    op.create_table(
        "release_notes",
        _id(),
        _at(),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("source_jira", sa.Text(), nullable=False),
        sa.Column("source_prs", sa.Text(), nullable=False),
        sa.Column("drafted_by", sa.Text(), nullable=False),
        sa.Column("lines_total", sa.Integer(), nullable=False),
        sa.Column("lines_fallback", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.CheckConstraint("source_jira IN ('live', 'stored', 'none')",
                           name=op.f("ck_release_notes_source_jira")),
        sa.CheckConstraint("source_prs IN ('seeded', 'none')",
                           name=op.f("ck_release_notes_source_prs")),
        sa.CheckConstraint("drafted_by IN ('model', 'template')",
                           name=op.f("ck_release_notes_drafted_by")),
        sa.CheckConstraint("lines_total >= 0 AND lines_fallback >= 0"
                           " AND lines_fallback <= lines_total",
                           name=op.f("ck_release_notes_counts")),
        sa.ForeignKeyConstraint(["release_id"], ["release.id"],
                                name=op.f("fk_release_notes_release_id_release")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_notes")),
    )
    op.create_index("ix_release_notes_release_id", "release_notes", ["release_id", "at"])
    op.create_table(
        "release_note_line",
        _id(),
        sa.Column("notes_id", sa.Integer(), nullable=False),
        sa.Column("audience", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("fallback", sa.Boolean(), nullable=False),
        sa.CheckConstraint("audience IN ('engineering', 'customer', 'cab')",
                           name=op.f("ck_release_note_line_audience")),
        sa.CheckConstraint("length(text) BETWEEN 1 AND 400",
                           name=op.f("ck_release_note_line_text")),
        sa.ForeignKeyConstraint(["notes_id"], ["release_notes.id"],
                                name=op.f("fk_release_note_line_notes_id_release_notes")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_note_line")),
        sa.UniqueConstraint("notes_id", "audience", "position",
                            name=op.f("uq_release_note_line_notes_id_audience_position")),
    )
    op.create_table(
        "release_note_cite",
        _id(),
        sa.Column("line_id", sa.Integer(), nullable=False),
        sa.Column("fact_id", sa.Text(), nullable=False),
        sa.CheckConstraint(f"fact_id ~ {FACT_ID}", name=op.f("ck_release_note_cite_fact_id")),
        sa.ForeignKeyConstraint(["line_id"], ["release_note_line.id"],
                                name=op.f("fk_release_note_cite_line_id_release_note_line")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_note_cite")),
        sa.UniqueConstraint("line_id", "fact_id",
                            name=op.f("uq_release_note_cite_line_id_fact_id")),
    )


def downgrade() -> None:
    op.drop_table("release_note_cite")
    op.drop_table("release_note_line")
    op.drop_table("release_notes")
    op.drop_table("release_fact")
