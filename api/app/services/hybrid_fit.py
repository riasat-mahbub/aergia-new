"""Session and persistence service for optional manual hybrid fit reports."""

from __future__ import annotations

import hashlib
import json
import secrets
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import hash_token
from app.hybrid_fit.core import assess_report, context_is_current, snapshot_context
from app.models.application import Application
from app.models.cv import CV
from app.models.hybrid_fit import HybridFitSession
from app.scanner.requirements import RequirementExtraction


HYBRID_FIT_SESSION_TTL = timedelta(hours=2)


class HybridFitError(Exception):
    """Base class for caller-safe hybrid fit service errors."""


class HybridFitNotFoundError(HybridFitError):
    """The requested application or session is unavailable to this owner."""


class HybridFitUnauthorizedError(HybridFitError):
    """The exchange code or session capability is invalid."""


class HybridFitExpiredError(HybridFitError):
    """The short-lived session has expired."""


class HybridFitConflictError(HybridFitError):
    """The session is stale, already consumed, or conflicts with newer data."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _db_utcnow() -> datetime:
    """Bind a naive UTC timestamp for SQLite's timezone-aware columns."""

    return _utcnow().replace(tzinfo=None)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _assessment_day() -> date:
    return _utcnow().date()


def _preliminary_report(application: Application) -> dict | None:
    """Reuse a stored same-JD scanner extraction without running inference."""

    result = application.scanner_result
    if not isinstance(result, dict) or result.get("schema_version") != "scanner-v1":
        return None
    extraction = result.get("requirement_extraction")
    if not isinstance(extraction, dict):
        return None
    try:
        parsed = RequirementExtraction.model_validate(extraction)
    except Exception:
        return None
    job_hash = hashlib.sha256(application.job_description.encode("utf-8")).hexdigest()
    if parsed.source_hash != job_hash:
        return None
    # A stale CV scan may still carry a useful JD inventory. Core reads the
    # extraction provenance and rebuilds all current CV locations itself.
    return result


class HybridFitService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _owned_application(self, application_id: str, user_id: str) -> Application | None:
        result = await self.db.execute(
            select(Application)
            .options(selectinload(Application.cv))
            .where(Application.id == application_id, Application.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def _latest_previous(self, application_id: str, user_id: str) -> dict | None:
        result = await self.db.execute(
            select(HybridFitSession.context_snapshot, HybridFitSession.canonical_result)
            .where(
                HybridFitSession.application_id == application_id,
                HybridFitSession.user_id == user_id,
                HybridFitSession.status == "submitted",
                HybridFitSession.canonical_result.is_not(None),
            )
            .order_by(HybridFitSession.submitted_at.desc(), HybridFitSession.created_at.desc())
            .limit(1)
        )
        previous = result.first()
        if previous is None or not isinstance(previous.context_snapshot, dict):
            return None
        canonical_result = previous.canonical_result
        report = canonical_result.get("report") if isinstance(canonical_result, dict) else None
        return {
            "context": deepcopy(previous.context_snapshot),
            "report": deepcopy(report if isinstance(report, dict) else canonical_result),
        }

    async def create_session(self, application_id: str, user_id: str, frontend_url: str) -> dict[str, Any]:
        application = await self._owned_application(application_id, user_id)
        if application is None:
            raise HybridFitNotFoundError("Application not found")
        if application.cv is None:
            raise HybridFitConflictError("Link a CV to this application before starting a fit assessment")
        if application.cv.user_id != user_id or not application.cv.is_active:
            raise HybridFitConflictError("The linked CV is unavailable for a fit assessment")
        if not application.job_description.strip():
            raise HybridFitConflictError("Add a job description before starting a fit assessment")

        context = snapshot_context(
            application.job_description,
            application.cv,
            _preliminary_report(application),
            previous=await self._latest_previous(application_id, user_id),
            as_of=_assessment_day(),
        )
        context_hash = context.get("context_hash")
        if not isinstance(context_hash, str) or len(context_hash) != 64:
            raise RuntimeError("Hybrid fit context did not include a valid context hash")

        code = secrets.token_urlsafe(32)
        now = _utcnow()
        # Starting a new session automatically supersedes earlier unsubmitted
        # capabilities for this application. The owner never needs a separate
        # cancellation action, and an older helper cannot submit over newer
        # review work.
        await self.db.execute(
            update(HybridFitSession)
            .where(
                HybridFitSession.application_id == application.id,
                HybridFitSession.user_id == user_id,
                HybridFitSession.status.in_(("created", "exchanged")),
            )
            .values(status="stale", capability_hash=None, updated_at=now)
        )
        session = HybridFitSession(
            user_id=user_id,
            application_id=application.id,
            source_cv_id=application.cv_id,
            source_cv_revision=application.cv.revision if application.cv is not None else None,
            code_hash=hash_token(code),
            status="created",
            expires_at=now + HYBRID_FIT_SESSION_TTL,
            context_hash=context_hash,
            context_snapshot=deepcopy(context),
            created_at=now,
            updated_at=now,
        )
        self.db.add(session)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise HybridFitConflictError("Another hybrid fit session just started; refresh and try again") from exc
        session_url = f"{frontend_url.rstrip('/')}/agent/fit/{session.id}"
        return {
            "session_id": session.id,
            "session_url": session_url,
            "code": code,
            "expires_at": session.expires_at,
        }

    async def exchange_code(self, session_id: str, code: str) -> dict[str, Any]:
        code_hash = hash_token(code.strip())
        result = await self.db.execute(
            select(HybridFitSession).where(HybridFitSession.code_hash == code_hash)
        )
        session = result.scalar_one_or_none()
        if session is None:
            raise HybridFitUnauthorizedError("Invalid hybrid fit code")
        if session.id != session_id:
            raise HybridFitUnauthorizedError("Invalid hybrid fit code")
        if _as_utc(session.expires_at) <= _utcnow():
            raise HybridFitExpiredError("Hybrid fit session expired")
        if session.status != "created":
            raise HybridFitConflictError("Hybrid fit code has already been exchanged")

        capability = secrets.token_urlsafe(32)
        now = _utcnow()
        updated = await self.db.execute(
            update(HybridFitSession)
            .where(
                HybridFitSession.id == session.id,
                HybridFitSession.code_hash == code_hash,
                HybridFitSession.status == "created",
                HybridFitSession.expires_at > _db_utcnow(),
            )
            .values(
                capability_hash=hash_token(capability),
                status="exchanged",
                exchanged_at=now,
                updated_at=now,
            )
        )
        if updated.rowcount != 1:
            raise HybridFitConflictError("Hybrid fit code has already been exchanged")
        await self.db.flush()
        return {
            "session_id": session.id,
            "capability": capability,
            "context_hash": session.context_hash,
            "expires_at": session.expires_at,
        }

    async def _session_for_capability(self, capability: str | None) -> HybridFitSession:
        if not capability or len(capability) > 128:
            raise HybridFitUnauthorizedError("Invalid hybrid fit capability")
        result = await self.db.execute(
            select(HybridFitSession).where(HybridFitSession.capability_hash == hash_token(capability))
        )
        session = result.scalar_one_or_none()
        if session is None:
            raise HybridFitUnauthorizedError("Invalid hybrid fit capability")
        if _as_utc(session.expires_at) <= _utcnow():
            raise HybridFitExpiredError("Hybrid fit session expired")
        return session

    async def _live_application_for_session(self, session: HybridFitSession) -> Application | None:
        return await self._owned_application(session.application_id, session.user_id)

    @staticmethod
    def _context_is_current(session: HybridFitSession, application: Application | None) -> bool:
        if application is None:
            return False
        # CV identity is a capability binding even when two CVs flatten to the
        # same text. The pure core separately decides whether semantic content
        # and policy inputs remain current.
        if application.cv_id != session.source_cv_id:
            return False
        if application.cv is None or application.cv.user_id != session.user_id or not application.cv.is_active:
            return False
        return context_is_current(
            session.context_snapshot,
            application.job_description,
            application.cv,
            as_of=_assessment_day(),
        )

    async def get_context(self, capability: str | None) -> dict[str, Any]:
        session = await self._session_for_capability(capability)
        if session.status not in {"exchanged", "submitted"}:
            raise HybridFitConflictError("Hybrid fit session is no longer active")
        application = await self._live_application_for_session(session)
        if not self._context_is_current(session, application):
            raise HybridFitConflictError("Hybrid fit context is stale; start a new session")
        return deepcopy(session.context_snapshot)

    async def submit(self, capability: str | None, context_hash: str, report: dict[str, Any]) -> dict[str, Any]:
        session = await self._session_for_capability(capability)
        if context_hash != session.context_hash:
            raise HybridFitConflictError("Submitted context hash does not match this session")
        request_hash = _canonical_hash(report)

        if session.status == "submitted":
            if session.submission_hash != request_hash or not isinstance(session.canonical_result, dict):
                raise HybridFitConflictError("A different report was already submitted for this session")
            application = await self._live_application_for_session(session)
            report_status = "current" if self._context_is_current(session, application) else "stale"
            return {
                "session_id": session.id,
                "status": report_status,
                "report_status": report_status,
                "report": deepcopy(session.canonical_result),
            }

        if session.status != "exchanged":
            raise HybridFitConflictError("Hybrid fit session cannot accept a report")
        application = await self._live_application_for_session(session)
        if not self._context_is_current(session, application):
            raise HybridFitConflictError("Hybrid fit context is stale; start a new session")
        if application is None:
            raise HybridFitConflictError("Application changed while the report was being assessed")
        observed_application_id = application.id
        observed_user_id = application.user_id
        observed_cv_id = application.cv_id
        observed_job_description = application.job_description
        observed_cv_revision = application.cv.revision if application.cv is not None else None

        canonical_result = assess_report(session.context_snapshot, report)
        if not isinstance(canonical_result, dict):
            raise RuntimeError("Hybrid fit assessment did not return an object")
        canonical_result = deepcopy(canonical_result)

        # Re-read the application and linked CV after canonicalization. If an
        # edit or relink raced this request, the report is rejected before it
        # can be stored as current. The owner endpoint also rechecks freshness
        # dynamically after later edits.
        application = await self._owned_application(session.application_id, session.user_id)
        if not self._context_is_current(session, application):
            raise HybridFitConflictError("Application changed while the report was being assessed")
        if application is None:
            raise HybridFitConflictError("Application changed while the report was being assessed")
        if (
            application.id != observed_application_id
            or application.user_id != observed_user_id
            or application.cv_id != observed_cv_id
            or application.job_description != observed_job_description
        ):
            raise HybridFitConflictError("Application changed while the report was being assessed")
        current_cv_revision = application.cv.revision if application.cv is not None else None
        # Pure semantic freshness allows harmless formatting-only CV edits,
        # while the CAS below fences a further write after this final reload.
        revision_changed = current_cv_revision != observed_cv_revision
        cv_revision_fence = current_cv_revision if revision_changed else observed_cv_revision

        now = _utcnow()
        application_fence = select(Application.id).where(
            Application.id == observed_application_id,
            Application.user_id == observed_user_id,
            Application.cv_id == observed_cv_id if observed_cv_id is not None else Application.cv_id.is_(None),
            Application.job_description == observed_job_description,
        ).exists()
        if observed_cv_id is None:
            cv_fence = True
        else:
            cv_fence = select(CV.id).where(
                CV.id == observed_cv_id,
                CV.user_id == observed_user_id,
                CV.revision == cv_revision_fence,
                CV.is_active.is_(True),
            ).exists()
        updated = await self.db.execute(
            update(HybridFitSession)
            .where(
                HybridFitSession.id == session.id,
                HybridFitSession.user_id == session.user_id,
                HybridFitSession.status == "exchanged",
                HybridFitSession.capability_hash == hash_token(capability or ""),
                HybridFitSession.context_hash == context_hash,
                HybridFitSession.expires_at > _db_utcnow(),
                application_fence,
                cv_fence,
            )
            .values(
                status="submitted",
                submitted_report=deepcopy(report),
                submission_hash=request_hash,
                canonical_result=canonical_result,
                submitted_at=now,
                updated_at=now,
            )
        )
        if updated.rowcount != 1:
            await self.db.refresh(session)
            if session.status == "submitted" and session.submission_hash == request_hash:
                live = await self._live_application_for_session(session)
                report_status = "current" if self._context_is_current(session, live) else "stale"
                return {
                    "session_id": session.id,
                    "status": report_status,
                    "report_status": report_status,
                    "report": deepcopy(session.canonical_result),
                }
            raise HybridFitConflictError("Hybrid fit session changed while the report was being submitted")
        await self.db.flush()
        return {
            "session_id": session.id,
            "status": "current",
            "report_status": "current",
            "report": canonical_result,
        }

    async def _owned_session(self, session_id: str, user_id: str) -> HybridFitSession | None:
        result = await self.db.execute(
            select(HybridFitSession)
            .where(HybridFitSession.id == session_id, HybridFitSession.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    def _effective_state(self, session: HybridFitSession, application: Application | None) -> str:
        if session.status in {"created", "exchanged"}:
            if _as_utc(session.expires_at) <= _utcnow():
                return "expired"
            if not self._context_is_current(session, application):
                return "stale"
        elif session.status == "submitted" and not self._context_is_current(session, application):
            return "stale"
        return session.status

    def _report_status(self, session: HybridFitSession | None, application: Application) -> str:
        if session is None or not isinstance(session.canonical_result, dict):
            return "not_reviewed"
        return "current" if self._context_is_current(session, application) else "stale"

    @staticmethod
    def _session_summary(session: HybridFitSession, state: str) -> dict[str, Any]:
        return {
            "session_id": session.id,
            "status": state,
            "expires_at": session.expires_at,
            "created_at": session.created_at,
            "submitted_at": session.submitted_at,
        }

    async def application_status(self, application_id: str, user_id: str) -> dict[str, Any]:
        application = await self._owned_application(application_id, user_id)
        if application is None:
            raise HybridFitNotFoundError("Application not found")
        latest_report_result = await self.db.execute(
            select(HybridFitSession)
            .where(
                HybridFitSession.application_id == application_id,
                HybridFitSession.user_id == user_id,
                HybridFitSession.status == "submitted",
                HybridFitSession.canonical_result.is_not(None),
            )
            .order_by(HybridFitSession.submitted_at.desc(), HybridFitSession.created_at.desc())
            .limit(1)
        )
        previous_report = latest_report_result.scalar_one_or_none()
        latest_active_result = await self.db.execute(
            select(HybridFitSession)
            .where(
                HybridFitSession.application_id == application_id,
                HybridFitSession.user_id == user_id,
                HybridFitSession.status.in_(("created", "exchanged")),
            )
            .order_by(HybridFitSession.created_at.desc())
            .limit(1)
        )
        latest_active = latest_active_result.scalar_one_or_none()
        report_status = self._report_status(previous_report, application)

        pending = (
            latest_active
            if latest_active is not None
            and self._effective_state(latest_active, application) in {"created", "exchanged"}
            else None
        )
        visible_session = pending or previous_report or latest_active
        session_response = (
            self._session_summary(visible_session, self._effective_state(visible_session, application))
            if visible_session is not None
            else None
        )
        return {
            "status": "pending" if pending is not None else report_status,
            "report_status": report_status,
            "report": deepcopy(previous_report.canonical_result) if previous_report is not None else None,
            "session": session_response,
        }

    async def session_status(self, session_id: str, user_id: str) -> dict[str, Any]:
        session = await self._owned_session(session_id, user_id)
        if session is None:
            raise HybridFitNotFoundError("Hybrid fit session not found")
        application = await self._owned_application(session.application_id, user_id)
        report_status = self._report_status(session, application) if application is not None else "stale"
        state = self._effective_state(session, application)
        return {
            "session_id": session.id,
            "application_id": session.application_id,
            "status": state,
            "report_status": report_status,
            "expires_at": session.expires_at,
            "created_at": session.created_at,
            "submitted_at": session.submitted_at,
            "report": deepcopy(session.canonical_result),
        }


__all__ = [
    "HYBRID_FIT_SESSION_TTL",
    "HybridFitConflictError",
    "HybridFitExpiredError",
    "HybridFitNotFoundError",
    "HybridFitService",
    "HybridFitUnauthorizedError",
]
