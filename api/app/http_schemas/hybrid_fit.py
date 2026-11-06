"""HTTP contracts for manual, advisory hybrid job-fit assessments."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


_SESSION_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HybridFitSessionCreateResponse(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    session_url: str = Field(min_length=1, max_length=2048)
    code: str = Field(min_length=16, max_length=128)
    expires_at: datetime


class HybridFitCodeExchange(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    code: str = Field(min_length=16, max_length=128)

    @field_validator("code")
    @classmethod
    def trim_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("code must not be blank")
        return value


class HybridFitExchangeResponse(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    capability: str = Field(min_length=16, max_length=128)
    context_hash: str = Field(min_length=64, max_length=64, pattern=_SHA256_PATTERN)
    expires_at: datetime


class HybridFitSubmitRequest(_StrictModel):
    context_hash: str = Field(min_length=64, max_length=64, pattern=_SHA256_PATTERN)
    report: dict[str, Any]


HybridFitReportStatus = Literal["not_reviewed", "current", "stale"]
HybridFitSessionState = Literal["created", "exchanged", "submitted", "expired", "stale"]


class HybridFitSessionSummary(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    status: HybridFitSessionState
    expires_at: datetime
    created_at: datetime
    submitted_at: datetime | None = None


class HybridFitApplicationStatusResponse(_StrictModel):
    # `status` reports in-flight work while `report_status` preserves whether
    # the last stored assessment is still current.
    status: Literal["pending", "not_reviewed", "current", "stale"]
    report_status: HybridFitReportStatus
    report: dict[str, Any] | None = None
    session: HybridFitSessionSummary | None = None


class HybridFitSessionStatusResponse(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    application_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    status: HybridFitSessionState
    report_status: HybridFitReportStatus
    expires_at: datetime
    created_at: datetime
    submitted_at: datetime | None = None
    report: dict[str, Any] | None = None


class HybridFitSubmitResponse(_StrictModel):
    session_id: str = Field(min_length=36, max_length=36, pattern=_SESSION_ID_PATTERN)
    status: Literal["current", "stale"]
    report_status: HybridFitReportStatus
    report: dict[str, Any]


__all__ = [
    "HybridFitApplicationStatusResponse",
    "HybridFitCodeExchange",
    "HybridFitExchangeResponse",
    "HybridFitSessionCreateResponse",
    "HybridFitSessionStatusResponse",
    "HybridFitSessionSummary",
    "HybridFitSubmitRequest",
    "HybridFitSubmitResponse",
]
