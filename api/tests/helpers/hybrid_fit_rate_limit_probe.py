"""Exercise the real FastAPI app and SlowAPI limiter in a fresh process."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient


SESSION_ID = "550e8400-e29b-41d4-a716-446655440000"
APPLICATION_ID = "550e8400-e29b-41d4-a716-446655440001"
CONTEXT_HASH = "a" * 64
EXPIRES_AT = datetime(2030, 1, 1, tzinfo=timezone.utc)
CREATED_AT = datetime(2029, 12, 31, tzinfo=timezone.utc)


class StubHybridFitService:
    """Return minimal valid payloads without touching a database or user data."""

    def __init__(self, _db):
        pass

    async def create_session(self, *_args):
        return {
            "session_id": SESSION_ID,
            "session_url": f"https://example.invalid/agent/fit/{SESSION_ID}",
            "code": "synthetic-one-time-code",
            "expires_at": EXPIRES_AT,
        }

    async def application_status(self, *_args):
        return {"status": "not_reviewed", "report_status": "not_reviewed", "report": None, "session": None}

    async def session_status(self, *_args):
        return {
            "session_id": SESSION_ID,
            "application_id": APPLICATION_ID,
            "status": "created",
            "report_status": "not_reviewed",
            "expires_at": EXPIRES_AT,
            "created_at": CREATED_AT,
            "submitted_at": None,
            "report": None,
        }

    async def exchange_code(self, *_args):
        return {
            "session_id": SESSION_ID,
            "capability": "synthetic-scoped-capability",
            "context_hash": CONTEXT_HASH,
            "expires_at": EXPIRES_AT,
        }

    async def get_context(self, *_args):
        return {"context_hash": CONTEXT_HASH, "requirements": []}

    async def submit(self, *_args):
        return {
            "session_id": SESSION_ID,
            "status": "current",
            "report_status": "current",
            "report": {"summary": "synthetic report"},
        }


async def _exercise_routes() -> None:
    from app.app import app
    from app.core.deps import get_current_user
    from app.core.rate_limit import limiter
    from app.db.session import get_db
    from app.routes import hybrid_fit

    assert limiter.enabled
    assert limiter._headers_enabled
    hybrid_fit.HybridFitService = StubHybridFitService

    async def fake_user():
        return SimpleNamespace(id="synthetic-user-id")

    async def fake_db():
        return None

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_db] = fake_db

    app_id = APPLICATION_ID
    session_id = SESSION_ID
    create_url = f"/api/v1/applications/{app_id}/hybrid-fit/sessions"
    context_hash = CONTEXT_HASH
    cases = [
        ("POST", create_url, {"json": {}}, 201, "session_id", SESSION_ID, 10),
        (
            "GET",
            f"/api/v1/applications/{app_id}/hybrid-fit",
            {},
            200,
            "report_status",
            "not_reviewed",
            30,
        ),
        (
            "GET",
            f"/api/v1/hybrid-fit/sessions/{session_id}",
            {},
            200,
            "session_id",
            SESSION_ID,
            30,
        ),
        (
            "POST",
            "/api/v1/hybrid-fit/exchange",
            {"json": {"session_id": SESSION_ID, "code": "synthetic-one-time-code"}},
            200,
            "context_hash",
            context_hash,
            10,
        ),
        (
            "GET",
            "/api/v1/hybrid-fit/context",
            {},
            200,
            "context_hash",
            context_hash,
            30,
        ),
        (
            "POST",
            "/api/v1/hybrid-fit/submit",
            {"json": {"context_hash": context_hash, "report": {"summary": "synthetic"}}},
            200,
            "status",
            "current",
            10,
        ),
    ]

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        for method, url, kwargs, status_code, field, value, limit in cases:
            response = await client.request(method, url, **kwargs)
            assert response.status_code == status_code, (url, response.text)
            assert response.json()[field] == value
            assert response.headers["x-ratelimit-limit"] == str(limit)
            assert response.headers["x-ratelimit-remaining"] == str(limit - 1)
            assert response.headers.get("x-ratelimit-reset")
            assert response.headers.get("retry-after")

        # The first create call above counts toward its 10/minute route limit.
        for _ in range(9):
            response = await client.post(create_url, json={})
            assert response.status_code == 201, response.text

        limited = await client.post(create_url, json={})
        assert limited.status_code == 429
        assert limited.json() == {"detail": "Rate limit exceeded"}


if __name__ == "__main__":
    asyncio.run(_exercise_routes())
