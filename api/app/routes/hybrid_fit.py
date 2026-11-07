"""Owner and scoped-capability HTTP adapters for hybrid fit sessions."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import Response as FastAPIResponse
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.db.session import get_db
from app.hybrid_fit.core import HybridFitError as HybridFitValidationError
from app.http_schemas.hybrid_fit import (
    HybridFitApplicationStatusResponse,
    HybridFitCodeExchange,
    HybridFitExchangeResponse,
    HybridFitSessionCreateResponse,
    HybridFitSessionStatusResponse,
    HybridFitSubmitRequest,
    HybridFitSubmitResponse,
)
from app.models.user import User
from app.services.hybrid_fit import (
    HybridFitConflictError,
    HybridFitExpiredError,
    HybridFitNotFoundError,
    HybridFitService,
    HybridFitUnauthorizedError,
)
from app.services.hybrid_fit_skill import build_hybrid_fit_skill_bundle


router = APIRouter()


def _bearer_capability(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, separator, value = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        return None
    value = value.strip()
    return value or None


def _raise_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HybridFitNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, HybridFitUnauthorizedError):
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid hybrid fit capability or code",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if isinstance(exc, HybridFitExpiredError):
        return HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc))
    if isinstance(exc, HybridFitConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, HybridFitValidationError):
        safe_diagnostics = []
        diagnostics = getattr(exc, "diagnostics", ())
        if not isinstance(diagnostics, (list, tuple)):
            diagnostics = ()
        for diagnostic in diagnostics[:50]:
            if not isinstance(diagnostic, dict):
                continue
            location = []
            diagnostic_location = diagnostic.get("loc", ())
            if not isinstance(diagnostic_location, (list, tuple)):
                diagnostic_location = ()
            for part in diagnostic_location[:20]:
                location.append(part if isinstance(part, int) else str(part)[:100])
            safe_diagnostics.append(
                {
                    "code": str(diagnostic.get("code", "invalid_report"))[:100],
                    "loc": location,
                    "type": str(diagnostic.get("type", "value_error"))[:100],
                }
            )
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": str(getattr(exc, "code", "invalid_report"))[:100],
                "errors": safe_diagnostics,
            },
        )
    if isinstance(exc, PydanticValidationError):
        diagnostics = []
        for error in exc.errors(include_input=False, include_context=False, include_url=False)[:50]:
            location = []
            for part in error.get("loc", ())[:20]:
                location.append(part if isinstance(part, int) else str(part)[:100])
            diagnostics.append({"loc": location, "type": str(error.get("type", "value_error"))[:100]})
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_report", "errors": diagnostics},
        )
    if isinstance(exc, (ValueError, TypeError)):
        # Core validation errors can include submitted text. Keep the wire
        # error stable and avoid echoing that private content.
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_report",
                "errors": [{"loc": [], "type": "value_error"}],
            },
        )
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Hybrid fit operation failed")


@router.post(
    "/applications/{application_id}/hybrid-fit/sessions",
    response_model=HybridFitSessionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("10/minute")
async def create_hybrid_fit_session(
    request: Request,
    response: Response,
    application_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).create_session(
            application_id,
            current_user.id,
            get_settings().frontend_url,
        )
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.get(
    "/applications/{application_id}/hybrid-fit",
    response_model=HybridFitApplicationStatusResponse,
)
@limiter.limit("30/minute")
async def get_application_hybrid_fit_status(
    request: Request,
    response: Response,
    application_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).application_status(application_id, current_user.id)
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.get(
    "/hybrid-fit/sessions/{session_id}",
    response_model=HybridFitSessionStatusResponse,
)
@limiter.limit("30/minute")
async def get_hybrid_fit_session_status(
    request: Request,
    response: Response,
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).session_status(session_id, current_user.id)
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.post("/hybrid-fit/exchange", response_model=HybridFitExchangeResponse)
@limiter.limit("10/minute")
async def exchange_hybrid_fit_code(
    request: Request,
    response: Response,
    data: HybridFitCodeExchange,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).exchange_code(data.session_id, data.code)
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.get("/hybrid-fit/context")
@limiter.limit("30/minute")
async def get_hybrid_fit_context(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).get_context(_bearer_capability(authorization))
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.post("/hybrid-fit/submit", response_model=HybridFitSubmitResponse)
@limiter.limit("10/minute")
async def submit_hybrid_fit_report(
    request: Request,
    response: Response,
    data: HybridFitSubmitRequest,
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await HybridFitService(db).submit(
            _bearer_capability(authorization),
            data.context_hash,
            data.report,
        )
    except Exception as exc:  # noqa: BLE001
        raise _raise_service_error(exc) from exc


@router.get("/hybrid-fit/skill.zip", response_class=FastAPIResponse)
@limiter.limit("30/minute")
async def download_hybrid_fit_skill(request: Request):
    try:
        bundle = build_hybrid_fit_skill_bundle()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The packaged aergia-fit skill is unavailable",
        ) from exc
    return Response(
        content=bundle.content,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="aergia-fit.zip"',
            "Cache-Control": "public, max-age=300",
            "ETag": f'"sha256-{bundle.sha256}"',
        },
    )


__all__ = ["router"]
