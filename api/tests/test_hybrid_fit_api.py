"""Manual hybrid fit session ownership, capability, freshness, and storage contracts."""

from __future__ import annotations

import copy
import io
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zipfile import ZipFile

import pytest
from app.core.auth import hash_token
from app.db.session import async_session
from app.models.application import Application
from app.models.cv import CV
from app.models.hybrid_fit import HybridFitSession
from app.scanner import service as scanner_service_module
from app.services import hybrid_fit as hybrid_fit_service_module
from app.services import pdf as pdf_service_module
from app.services.pdf import PDFUnavailableError


@pytest.fixture(autouse=True)
def no_pdf_render_for_semantic_session_tests(monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise PDFUnavailableError("PDF rendering is unrelated to a manual hybrid assessment")

    monkeypatch.setattr(pdf_service_module.PDFService, "render_payload", unavailable)


async def _auth_headers(client, prefix: str) -> dict[str, str]:
    email = f"{prefix}-{uuid4().hex}@example.com"
    password = "testpass123"
    registered = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert registered.status_code == 201
    logged_in = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert logged_in.status_code == 200
    return {"Authorization": f"Bearer {logged_in.json()['access_token']}"}


async def _application(client, headers: dict[str, str], prefix: str = "Hybrid") -> tuple[dict, dict]:
    cv_response = await client.post(
        "/api/v1/cvs",
        headers=headers,
        json={
            "title": f"{prefix} CV",
            "sections": [
                {
                    "id": "profile",
                    "type": "profile",
                    "title": "Profile",
                    "enabled": True,
                    "data": {"name": "Example Candidate", "title": "Software Engineer"},
                },
                {
                    "id": "work",
                    "type": "experience",
                    "title": "Experience",
                    "enabled": True,
                    "data": [
                        {"id": "job-1", "position": "Engineer", "description": "Built Python APIs with PostgreSQL."}
                    ],
                },
            ],
        },
    )
    assert cv_response.status_code == 201, cv_response.text
    cv = cv_response.json()
    application_response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={
            "company": f"{prefix} Labs",
            "role": "Software Engineer",
            "job_description": "Candidates must have at least 5 years of Python development experience and build reliable APIs.",
        },
    )
    assert application_response.status_code == 201, application_response.text
    application = application_response.json()
    linked = await client.patch(
        f"/api/v1/applications/{application['id']}",
        headers=headers,
        json={"cv_id": cv["id"]},
    )
    assert linked.status_code == 200, linked.text
    return linked.json(), cv


def _leaf_ids(node: dict) -> list[str]:
    if node.get("kind") == "leaf":
        return [node["id"]]
    result: list[str] = []
    if isinstance(node.get("subject"), dict):
        result.extend(_leaf_ids(node["subject"]))
    for key in ("children", "examples"):
        for child in node.get(key, []):
            if isinstance(child, dict):
                result.extend(_leaf_ids(child))
    return result


def _report_from_context(context: dict, *, inventory_complete: bool = False) -> dict:
    report = copy.deepcopy(context["template"])
    report["inventory_complete"] = inventory_complete
    reviewed = {requirement["id"] for requirement in report["requirements"]}
    reviewed.update(context["delta"].get("affected_requirement_ids", []))
    report["reviewed_requirement_ids"] = sorted(reviewed) if inventory_complete else []
    report["assessments"] = [
        {
            "leaf_id": leaf_id,
            "status": "not_evidenced",
            "reason": "The frozen CV does not show this evidence.",
            "citations": [],
        }
        for requirement in report["requirements"]
        for leaf_id in _leaf_ids(requirement["expression"])
    ]
    return report


async def _start_session(client, headers, application_id: str) -> tuple[dict, dict]:
    created = await client.post(
        f"/api/v1/applications/{application_id}/hybrid-fit/sessions",
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    exchanged = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": body["session_id"], "code": body["code"]},
    )
    assert exchanged.status_code == 200, exchanged.text
    context_response = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {exchanged.json()['capability']}"},
    )
    assert context_response.status_code == 200, context_response.text
    return body, {**exchanged.json(), "context": context_response.json()}


@pytest.mark.asyncio
async def test_hybrid_fit_auth_ownership_exchange_and_hash_only_storage(client, monkeypatch):
    owner = await _auth_headers(client, "hybrid-owner")
    other = await _auth_headers(client, "hybrid-other")
    application, _cv = await _application(client, owner, "Hybrid ownership")
    application_id = application["id"]

    client.cookies.clear()
    unauthorized = await client.post(f"/api/v1/applications/{application_id}/hybrid-fit/sessions")
    assert unauthorized.status_code == 401, unauthorized.text

    # No scanner is run to fill a missing baseline. The pure core supplies a
    # deterministic rule-only inventory for the manual reviewer to repair.
    def no_scan(*_args, **_kwargs):
        raise AssertionError("manual fit must not invoke the scanner")

    monkeypatch.setattr(scanner_service_module.ScannerService, "scan", no_scan)
    created = await client.post(
        f"/api/v1/applications/{application_id}/hybrid-fit/sessions",
        headers=owner,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["session_url"].endswith(f"/agent/fit/{body['session_id']}")
    assert "code=" not in body["session_url"]

    cross_owner = await client.get(f"/api/v1/hybrid-fit/sessions/{body['session_id']}", headers=other)
    assert cross_owner.status_code == 404
    cross_application = await client.get(f"/api/v1/applications/{application_id}/hybrid-fit", headers=other)
    assert cross_application.status_code == 404

    exchanged = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": body["session_id"], "code": body["code"]},
    )
    assert exchanged.status_code == 200, exchanged.text
    exchange_body = exchanged.json()
    assert exchange_body["context_hash"]
    replayed = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": body["session_id"], "code": body["code"]},
    )
    assert replayed.status_code == 409

    wrong_session = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": str(uuid4()), "code": "invalid-code-value-that-is-long-enough"},
    )
    assert wrong_session.status_code == 401

    context = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {exchange_body['capability']}"},
    )
    assert context.status_code == 200, context.text
    assert context.json()["context_hash"] == exchange_body["context_hash"]
    assert context.json()["baseline_origin"].startswith("rule_only")
    assert context.json()["template"]["version"] == "hybrid-fit-v1"
    assert context.json()["diagnostics"]

    async with async_session() as db:
        session = await db.get(HybridFitSession, body["session_id"])
        assert session is not None
        assert session.code_hash == hash_token(body["code"])
        assert session.code_hash != body["code"]
        assert session.capability_hash == hash_token(exchange_body["capability"])
        assert session.capability_hash != exchange_body["capability"]


@pytest.mark.asyncio
async def test_new_session_supersedes_old_and_successful_report_preserves_cv_and_scanner(client):
    owner = await _auth_headers(client, "hybrid-replace")
    application, cv = await _application(client, owner, "Hybrid replacement")
    application_id = application["id"]
    async with async_session() as db:
        saved_application = await db.get(Application, application_id)
        saved_cv = await db.get(CV, cv["id"])
        assert saved_application is not None and saved_cv is not None
        saved_application.scanner_result = {"preserve": "scanner snapshot"}
        await db.commit()
        cv_sections_before = copy.deepcopy(saved_cv.sections)

    first = await client.post(
        f"/api/v1/applications/{application_id}/hybrid-fit/sessions", headers=owner
    )
    assert first.status_code == 201
    first_body = first.json()
    first_exchange = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": first_body["session_id"], "code": first_body["code"]},
    )
    assert first_exchange.status_code == 200
    first_capability = first_exchange.json()["capability"]

    second, second_exchange = await _start_session(client, owner, application_id)
    old_context = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {first_capability}"},
    )
    assert old_context.status_code == 401
    old_code_replay = await client.post(
        "/api/v1/hybrid-fit/exchange",
        json={"session_id": first_body["session_id"], "code": first_body["code"]},
    )
    assert old_code_replay.status_code == 409

    report = _report_from_context(second_exchange["context"])
    submitted = await client.post(
        "/api/v1/hybrid-fit/submit",
        headers={"Authorization": f"Bearer {second_exchange['capability']}"},
        json={"context_hash": second_exchange["context_hash"], "report": report},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "current"
    assert submitted.json()["report"]["canonical_report"]["version"] == "hybrid-fit-v1"

    owner_status = await client.get(
        f"/api/v1/applications/{application_id}/hybrid-fit", headers=owner
    )
    assert owner_status.status_code == 200, owner_status.text
    assert owner_status.json()["status"] == "current"
    assert owner_status.json()["report_status"] == "current"
    assert owner_status.json()["report"] is not None
    assert owner_status.json()["session"]["session_id"] == second["session_id"]

    third = await client.post(
        f"/api/v1/applications/{application_id}/hybrid-fit/sessions", headers=owner
    )
    assert third.status_code == 201, third.text
    while_pending = await client.get(
        f"/api/v1/applications/{application_id}/hybrid-fit", headers=owner
    )
    assert while_pending.status_code == 200
    assert while_pending.json()["status"] == "pending"
    assert while_pending.json()["report_status"] == "current"
    assert while_pending.json()["report"] is not None
    assert while_pending.json()["session"]["session_id"] == third.json()["session_id"]

    async with async_session() as db:
        persisted = await db.get(Application, application_id)
        persisted_cv = await db.get(CV, cv["id"])
        assert persisted is not None and persisted_cv is not None
        assert persisted.scanner_result == {"preserve": "scanner snapshot"}
        assert persisted_cv.sections == cv_sections_before
        first_session = await db.get(HybridFitSession, first_body["session_id"])
        assert first_session is not None
        assert first_session.status == "stale"
        assert first_session.capability_hash is None
        second_session = await db.get(HybridFitSession, second["session_id"])
        assert second_session is not None
        assert second_session.status == "submitted"


@pytest.mark.asyncio
async def test_submit_rechecks_live_inputs_before_storing_canonical_result(client, monkeypatch):
    owner = await _auth_headers(client, "hybrid-stale-submit")
    application, _cv = await _application(client, owner, "Hybrid stale submit")
    session_body, exchange = await _start_session(client, owner, application["id"])
    report = _report_from_context(exchange["context"])

    real_owned_application = hybrid_fit_service_module.HybridFitService._owned_application
    calls = 0

    async def changed_after_assessment(self, application_id, user_id):
        nonlocal calls
        current = await real_owned_application(self, application_id, user_id)
        calls += 1
        if calls == 2 and current is not None:
            # Simulate a concurrent job edit between report assessment and
            # the service's final freshness fence. The request must roll back.
            current.job_description = "Changed while the manual review was being submitted."
        return current

    monkeypatch.setattr(
        hybrid_fit_service_module.HybridFitService,
        "_owned_application",
        changed_after_assessment,
    )
    response = await client.post(
        "/api/v1/hybrid-fit/submit",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
        json={"context_hash": exchange["context_hash"], "report": report},
    )
    assert response.status_code == 409

    async with async_session() as db:
        persisted_session = await db.get(HybridFitSession, session_body["session_id"])
        persisted_application = await db.get(Application, application["id"])
        assert persisted_session is not None and persisted_application is not None
        assert persisted_session.status == "exchanged"
        assert persisted_session.canonical_result is None
        assert persisted_application.job_description == application["job_description"]


@pytest.mark.asyncio
async def test_incomplete_inventory_can_be_repaired_and_invalid_report_can_retry(client):
    owner = await _auth_headers(client, "hybrid-repair")
    application, _cv = await _application(client, owner, "Hybrid repair")
    session_body, exchange = await _start_session(client, owner, application["id"])
    context = exchange["context"]
    assert context["baseline_origin"].startswith("rule_only")

    repaired = _report_from_context(context, inventory_complete=True)
    assert repaired["inventory_complete"] is True
    assert repaired["requirements"]
    invalid = copy.deepcopy(repaired)
    invalid["assessments"] = []
    first_attempt = await client.post(
        "/api/v1/hybrid-fit/submit",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
        json={"context_hash": exchange["context_hash"], "report": invalid},
    )
    assert first_attempt.status_code == 422, first_attempt.text
    error = first_attempt.json()["detail"]
    assert error["code"]
    assert error["errors"]
    assert "Candidates must" not in first_attempt.text
    assert "Python development" not in first_attempt.text

    repaired_attempt = await client.post(
        "/api/v1/hybrid-fit/submit",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
        json={"context_hash": exchange["context_hash"], "report": repaired},
    )
    assert repaired_attempt.status_code == 200, repaired_attempt.text
    canonical = repaired_attempt.json()["report"]
    assert canonical["inventory_complete"] is True
    assert canonical["score_available"] is True
    assert isinstance(canonical["job_fit"], (int, float))

    async with async_session() as db:
        persisted = await db.get(HybridFitSession, session_body["session_id"])
        assert persisted is not None
        assert persisted.status == "submitted"
        assert persisted.canonical_result["inventory_complete"] is True


@pytest.mark.asyncio
async def test_staleness_tracks_job_and_cv_text_but_ignores_formatting(client):
    owner = await _auth_headers(client, "hybrid-freshness")
    application, cv = await _application(client, owner, "Hybrid freshness")
    _session_body, exchange = await _start_session(client, owner, application["id"])
    report = _report_from_context(exchange["context"], inventory_complete=True)
    submitted = await client.post(
        "/api/v1/hybrid-fit/submit",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
        json={"context_hash": exchange["context_hash"], "report": report},
    )
    assert submitted.status_code == 200, submitted.text

    async with async_session() as db:
        saved_cv = await db.get(CV, cv["id"])
        assert saved_cv is not None
        saved_cv.customizations = {"layout": {"alignment": "left"}}
        saved_cv.revision += 1
        await db.commit()

    format_only = await client.get(
        f"/api/v1/applications/{application['id']}/hybrid-fit", headers=owner
    )
    assert format_only.status_code == 200
    assert format_only.json()["status"] == "current"
    assert format_only.json()["report_status"] == "current"
    frozen_context = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
    )
    assert frozen_context.status_code == 200

    async with async_session() as db:
        saved_cv = await db.get(CV, cv["id"])
        assert saved_cv is not None
        saved_cv.sections = [
            {
                "id": "work",
                "type": "experience",
                "title": "Experience",
                "enabled": True,
                "data": [
                    {"id": "job-1", "position": "Engineer", "description": "Built Go services for payment processing."}
                ],
            }
        ]
        saved_cv.revision += 1
        await db.commit()

    changed_cv = await client.get(
        f"/api/v1/applications/{application['id']}/hybrid-fit", headers=owner
    )
    assert changed_cv.status_code == 200
    assert changed_cv.json()["status"] == "stale"
    assert changed_cv.json()["report_status"] == "stale"
    stale_context = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
    )
    assert stale_context.status_code == 409

    async with async_session() as db:
        saved_application = await db.get(Application, application["id"])
        assert saved_application is not None
        saved_application.job_description = "A different job description changes the frozen assessment."
        await db.commit()
    changed_job = await client.get(
        f"/api/v1/applications/{application['id']}/hybrid-fit", headers=owner
    )
    assert changed_job.status_code == 200
    assert changed_job.json()["report_status"] == "stale"


@pytest.mark.asyncio
async def test_expired_capability_is_rejected_without_rewriting_session_state(client):
    owner = await _auth_headers(client, "hybrid-expired")
    application, _cv = await _application(client, owner, "Hybrid expired")
    session_body, exchange = await _start_session(client, owner, application["id"])
    async with async_session() as db:
        session = await db.get(HybridFitSession, session_body["session_id"])
        assert session is not None
        session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        await db.commit()

    expired = await client.get(
        "/api/v1/hybrid-fit/context",
        headers={"Authorization": f"Bearer {exchange['capability']}"},
    )
    assert expired.status_code == 410
    owner_status = await client.get(
        f"/api/v1/hybrid-fit/sessions/{session_body['session_id']}", headers=owner
    )
    assert owner_status.status_code == 200
    assert owner_status.json()["status"] == "expired"

    async with async_session() as db:
        persisted = await db.get(HybridFitSession, session_body["session_id"])
        assert persisted is not None
        assert persisted.status == "exchanged"
        assert persisted.canonical_result is None


@pytest.mark.asyncio
async def test_hybrid_fit_skill_zip_is_deterministic_and_self_contained(client):
    first = await client.get("/api/v1/hybrid-fit/skill.zip")
    second = await client.get("/api/v1/hybrid-fit/skill.zip")
    assert first.status_code == second.status_code == 200
    assert first.headers["content-type"].startswith("application/zip")
    assert first.content == second.content
    assert first.headers["etag"] == second.headers["etag"]
    with ZipFile(io.BytesIO(first.content)) as archive:
        names = archive.namelist()
    assert "aergia-fit/SKILL.md" in names
    assert "aergia-fit/scripts/session.mjs" in names
    assert all(name.startswith("aergia-fit/") for name in names)
