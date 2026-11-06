"""add isolated manual hybrid fit sessions

Revision ID: x1y2z3a4
Revises: w1x2y3z4
Create Date: 2026-11-06 00:00:00

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "x1y2z3a4"
down_revision: str | None = "w1x2y3z4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hybrid_fit_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("source_cv_id", sa.String(length=36), nullable=True),
        sa.Column("source_cv_revision", sa.Integer(), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("capability_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="created", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("exchanged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("context_hash", sa.String(length=64), nullable=False),
        sa.Column("context_snapshot", sa.JSON(), nullable=False),
        sa.Column("submitted_report", sa.JSON(), nullable=True),
        sa.Column("submission_hash", sa.String(length=64), nullable=True),
        sa.Column("canonical_result", sa.JSON(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('created', 'exchanged', 'submitted', 'expired', 'stale')",
            name="ck_hybrid_fit_sessions_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash", name="uq_hybrid_fit_sessions_code_hash"),
        sa.UniqueConstraint("capability_hash", name="uq_hybrid_fit_sessions_capability_hash"),
    )
    op.create_index("ix_hybrid_fit_sessions_user_id", "hybrid_fit_sessions", ["user_id"], unique=False)
    op.create_index(
        "ix_hybrid_fit_sessions_application_id", "hybrid_fit_sessions", ["application_id"], unique=False
    )
    op.create_index(
        "ix_hybrid_fit_sessions_application_created",
        "hybrid_fit_sessions",
        ["application_id", "created_at"],
        unique=False,
    )
    op.create_index("ix_hybrid_fit_sessions_expires_at", "hybrid_fit_sessions", ["expires_at"], unique=False)
    op.create_index(
        "uq_hybrid_fit_sessions_one_active_per_application",
        "hybrid_fit_sessions",
        ["application_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('created', 'exchanged')"),
        postgresql_where=sa.text("status IN ('created', 'exchanged')"),
    )


def downgrade() -> None:
    op.drop_index("uq_hybrid_fit_sessions_one_active_per_application", table_name="hybrid_fit_sessions")
    op.drop_index("ix_hybrid_fit_sessions_expires_at", table_name="hybrid_fit_sessions")
    op.drop_index("ix_hybrid_fit_sessions_application_created", table_name="hybrid_fit_sessions")
    op.drop_index("ix_hybrid_fit_sessions_application_id", table_name="hybrid_fit_sessions")
    op.drop_index("ix_hybrid_fit_sessions_user_id", table_name="hybrid_fit_sessions")
    op.drop_table("hybrid_fit_sessions")
