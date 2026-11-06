"""Short-lived, read-only sessions for manual hybrid job-fit assessment."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class HybridFitSession(Base):
    """Frozen assessment inputs and one narrowly scoped submission capability.

    Only hashes for the one-time exchange code and bearer capability are
    persisted. A submitted report is kept separately from its canonical
    server result so identical retries can be recognized without trusting a
    client's cached result.
    """

    __tablename__ = "hybrid_fit_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Identity is fenced independently from semantic content: relinking an
    # identical CV must invalidate a capability created for its predecessor.
    source_cv_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_cv_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    capability_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="created", server_default="created")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exchanged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    context_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    submitted_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    submission_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    canonical_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'exchanged', 'submitted', 'expired', 'stale')",
            name="ck_hybrid_fit_sessions_status",
        ),
        Index("ix_hybrid_fit_sessions_application_created", "application_id", "created_at"),
        Index("ix_hybrid_fit_sessions_expires_at", "expires_at"),
        Index(
            "uq_hybrid_fit_sessions_one_active_per_application",
            "application_id",
            unique=True,
            sqlite_where=text("status IN ('created', 'exchanged')"),
            postgresql_where=text("status IN ('created', 'exchanged')"),
        ),
    )


__all__ = ["HybridFitSession"]
