"""Pure current and historical tailoring contracts (no browser runtime)."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.document_schema.capabilities import capabilities_hash, renderer_capabilities
from app.http_schemas.profile import UserProfile
from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.service import ScannerService
from app.http_schemas.tailoring import (
    PROTOCOL_VERSION,
    TailoringCandidateCV,
    TailoringCodeExchange,
    TailoringContextResponse,
    TailoringPreviewResponse,
    TailoringSessionStatusResponse,
    TailoringSubmitRequest,
)
from app.http_schemas.tailoring_evaluation import TAILORING_EVALUATION_VERSION
from app.models.tailoring_session import TailoringSession
from app.services.tailoring import (
    TailoringService,
    _application_context_snapshot,
    fresh_tailoring_sections,
)
from app.services.tailoring_evaluation import evaluate_tailoring


def _candidate() -> TailoringCandidateCV:
    return TailoringCandidateCV.model_validate(
        {
            "title": "Platform CV",
            "template_id": "minimal",
            "sections": [
                {
                    "id": "profile",
                    "type": "profile",
                    "title": "Profile",
                    "enabled": True,
                    "data": {"name": "Ada", "summary": "Platform engineer"},
                    "style": {"subsection": {"text_align": "left"}},
                },
                {
                    "id": "skills",
                    "type": "skills",
                    "title": "Skills",
                    "enabled": True,
                    "data": [{"id": "skills-1", "category": "Languages", "items": ["Python"]}],
                },
            ],
            "customizations": {"accent_color": "#123456", "spacing": "compact", "flags": {"default_link_style": True}},
        }
    )


class _FixtureExtractor:
    def extract(self, job_description: str):
        return extract_requirements_from_entities(job_description, {"entities": {}})


def _scanner_result() -> tuple[dict, object]:
    scanner = ScannerService(extractor=_FixtureExtractor())
    result = scanner.scan("Build Python APIs", _candidate())
    return result.model_dump(mode="json"), result


def test_protocol_v10_is_complete_candidate_only_and_requires_preview_binding():
    candidate = _candidate()
    assert PROTOCOL_VERSION == 10
    assert candidate.customizations.accent_color == "#123456"
    assert candidate.sections[0].style is not None
    with pytest.raises(ValidationError):
        TailoringCodeExchange.model_validate({"protocol_version": 1, "code": "x" * 16})
    with pytest.raises(ValidationError):
        TailoringSubmitRequest.model_validate({"context_hash": "a" * 64, "changes": []})
    with pytest.raises(ValidationError):
        TailoringSubmitRequest.model_validate(
            {
                "context_hash": "a" * 64,
                "evaluation_id": "evaluation_0123456789abcdef",
                "candidate_hash": "b" * 64,
                "candidate": candidate,
                "review_notes": ["x" * 1_001],
            }
        )
    with pytest.raises(ValidationError):
        TailoringSubmitRequest.model_validate({
            "context_hash": "a" * 64,
            "evaluation_id": "evaluation_0123456789abcdef",
            "expected_candidate_hash": "b" * 64,
            "candidate_hash": "b" * 64,
            "candidate": candidate,
        })


def test_preview_returns_the_canonical_candidate_used_for_hashing_and_submit_binding():
    scanner_result, scanner_model = _scanner_result()
    evaluation = evaluate_tailoring(scanner_model.requirement_extraction, scanner_model, "b" * 64)
    candidate = _candidate()
    preview = TailoringPreviewResponse.model_validate(
        {
            "format": "pdf",
            "pdf_base64": "cGRm",
            "pdf_sha256": "c" * 64,
            "page_count": 1,
            "evaluation_id": "evaluation_0123456789abcdef",
            "candidate_hash": "b" * 64,
            "candidate": candidate.model_dump(mode="json"),
            "scanner_result": scanner_result,
            "evaluation": evaluation.model_dump(mode="json"),
            "render_warnings": ["Review length for the target role."],
        }
    )
    request = TailoringSubmitRequest.model_validate(
        {
            "context_hash": "a" * 64,
            "evaluation_id": preview.evaluation_id,
            "candidate_hash": preview.candidate_hash,
            "candidate": preview.candidate,
        }
    )

    assert preview.scanner_result.schema_version == "scanner-v1"
    assert preview.scanner_result.versions.semantic_score_version == "job-fit-v5"
    assert preview.evaluation.version == TAILORING_EVALUATION_VERSION
    assert preview.evaluation.candidate_hash == preview.candidate_hash
    assert preview.render_warnings == ["Review length for the target role."]
    assert request.candidate_hash == preview.candidate_hash
    assert request.evaluation_id == preview.evaluation_id
    assert request.candidate == preview.candidate


def test_context_is_one_full_dossier_and_does_not_expose_retired_retrieval_fields():
    capabilities = renderer_capabilities()
    scanner_result, _ = _scanner_result()
    assert capabilities["version"] == 2
    assert capabilities["tailoring"]["mode"] == "complete_candidate"
    assert capabilities["tailoring"]["operations"] == ["generate_candidate"]
    assert "customizations" in capabilities["document"]
    assert capabilities["tailoring"]["candidate_content"] == "editable_except_server_owned_profile_identity"
    assert capabilities["document"]["section_types"]["experience"]["fields"]["company"]["editable"] is True
    assert capabilities["document"]["section_types"]["profile"]["fields"]["email"]["server_owned"] is True
    location = capabilities["document"]["section_types"]["profile"]["fields"]["location"]
    assert location["server_owned"] is False
    assert location["editable"] is True
    assert "location" not in capabilities["tailoring"]["server_owned_profile_fields"]
    contact_selection = capabilities["tailoring"]["profile_contact_selection"]
    assert contact_selection["missing_fields"] == "include_saved_values_for_protocol_v10_compatibility"
    assert contact_selection["scalar_fields"]["email"]["opt_out_value"] == ""
    assert contact_selection["site"]["opt_out"]["field"] == "site_url"
    assert contact_selection["site"]["opt_out_effect"] == "blank_both_values_and_keep_empty_url_marker"
    assert contact_selection["social_links"]["match_by"] == "exact_saved_url"
    assert contact_selection["social_links"]["values"] == "saved_url_label_and_icon"
    certification_description = capabilities["document"]["section_types"]["certifications"]["fields"]["description"]
    assert certification_description["type"] == "rich_text"
    assert certification_description["editable"] is True
    context = TailoringContextResponse.model_validate(
        {
            "protocol_version": 10,
            "session_id": "session",
            "application_id": "application",
            "source_cv_id": None,
            "expires_at": datetime.now(timezone.utc),
            "context_hash": "a" * 64,
            "job": {"company": "Example", "role": "Engineer", "description": "Build APIs", "user_instructions": None},
            "dossier": "Profile: Ada\n\nLibrary experience: unrelated source sentinel.",
            "templates": [{"id": "minimal", "name": "Minimal", "manifest": {}}],
            "selected_template_id": "minimal",
            "selected_template_manifest": {},
            "capabilities": capabilities,
            "capabilities_hash": capabilities_hash(capabilities),
            "evaluation_version": TAILORING_EVALUATION_VERSION,
            "scanner_context": {
                "schema_version": "scanner-v1",
                "versions": scanner_result["versions"],
                "requirement_extraction": scanner_result["requirement_extraction"],
                "source_scan": None,
            },
        }
    )
    assert context.protocol_version == 10
    assert context.evaluation_version == TAILORING_EVALUATION_VERSION
    assert "Ada" in context.dossier
    assert "unrelated source sentinel" in context.dossier
    with pytest.raises(ValidationError):
        TailoringContextResponse.model_validate(
            context.model_dump(mode="json") | {"candidate_index": {"row_count": 0}}
        )
    with pytest.raises(ValidationError):
        TailoringSessionStatusResponse.model_validate(
            {
                "protocol_version": 4,
                "session_id": "session",
                "application_id": "application",
                "status": "draft_ready",
                "expires_at": datetime.now(timezone.utc),
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "attempts": 1,
                "capability": "secret",
            }
        )


def test_candidate_normalization_preserves_tailored_location_and_injects_server_owned_identity():
    profile = UserProfile(
        name="Ada Lovelace",
        email="ada@example.com",
        location="42 Example Street, Halifax, NS",
    )
    candidate = _candidate()
    candidate.sections[0].data["location"] = "Halifax, NS, Canada"
    candidate.sections[0].data["phone"] = "555-0100"
    candidate.sections[0].data["social_links"] = [{"label": "LinkedIn", "url": "https://example.test/fake"}]
    candidate.sections[0].data["photo_url"] = "https://example.test/fake.png"
    parts = {
        "manifest_by_id": {"minimal": {"manifest_version": 2}},
        "profile": profile,
    }
    normalized, sections = TailoringService._normalize_candidate(candidate, parts)
    assert normalized["sections"][0]["data"]["name"] == "Ada Lovelace"
    assert normalized["sections"][0]["data"]["email"] == "ada@example.com"
    assert normalized["sections"][0]["data"]["location"] == "Halifax, NS, Canada"
    assert "phone" not in normalized["sections"][0]["data"]
    assert normalized["sections"][0]["data"]["social_links"] == []
    assert "photo_url" not in normalized["sections"][0]["data"]
    assert sections[0]["style"]["subsection"]["text_align"] == "left"


def test_candidate_contact_selection_uses_profile_values_and_is_idempotent():
    profile = UserProfile(
        name="Ada Lovelace",
        email="ada@example.com",
        phone="555-0100",
        site_text="Portfolio",
        site_url="https://ada.example/profile",
        show_urls=True,
        email_link=False,
        social_links=[
            {"label": "LinkedIn", "url": "https://linkedin.example/ada", "icon": "linkedin"},
            {"label": "GitHub", "url": "https://github.example/ada", "icon": "github"},
        ],
    )
    candidate = _candidate()
    candidate.sections[0].data.update(
        {
            "name": "Untrusted Name",
            "email": "untrusted@example.test",
            "phone": " ",
            "site_text": "Untrusted label",
            "site_url": "",
            "social_links": [
                {"label": "Fake LinkedIn", "url": "https://linkedin.example/ada", "icon": "facebook"},
                {"label": "Unlisted", "url": "https://unlisted.example/ada", "icon": "globe"},
            ],
        }
    )
    parts = {"manifest_by_id": {"minimal": {"manifest_version": 2}}, "profile": profile}
    normalized, _sections = TailoringService._normalize_candidate(candidate, parts)

    data = normalized["sections"][0]["data"]
    assert data["name"] == "Ada Lovelace"
    assert data["email"] == "ada@example.com"
    assert data["phone"] == ""
    assert data["site_text"] == ""
    assert data["site_url"] == ""
    assert data["social_links"] == [
        {"label": "LinkedIn", "url": "https://linkedin.example/ada", "icon": "linkedin"}
    ]
    assert data["email_link"] is False
    assert data["show_urls"] is True

    renormalized, _sections = TailoringService._normalize_candidate(
        TailoringCandidateCV.model_validate(normalized), parts
    )
    assert renormalized == normalized
    assert TailoringService._candidate_hash(renormalized) == TailoringService._candidate_hash(normalized)
    assert profile.email == "ada@example.com"
    assert profile.site_url == "https://ada.example/profile"
    assert [link.url for link in profile.social_links] == [
        "https://linkedin.example/ada",
        "https://github.example/ada",
    ]


def test_missing_contact_selection_retains_all_saved_values_for_protocol_v10():
    profile = UserProfile(
        name="Ada Lovelace",
        email="ada@example.com",
        phone="555-0100",
        site_text="Portfolio",
        site_url="https://ada.example/profile",
        social_links=[
            {"label": "LinkedIn", "url": "https://linkedin.example/ada", "icon": "linkedin"},
            {"label": "GitHub", "url": "https://github.example/ada", "icon": "github"},
        ],
    )
    parts = {"manifest_by_id": {"minimal": {"manifest_version": 2}}, "profile": profile}
    normalized, _sections = TailoringService._normalize_candidate(_candidate(), parts)

    data = normalized["sections"][0]["data"]
    assert data["email"] == "ada@example.com"
    assert data["phone"] == "555-0100"
    assert data["site_text"] == "Portfolio"
    assert data["site_url"] == "https://ada.example/profile"
    assert data["social_links"] == [link.model_dump(mode="json") for link in profile.social_links]


def test_no_source_scaffold_has_profile_and_empty_entry_sections():
    sections = fresh_tailoring_sections("session", {"name": "Ada"})
    assert sections[0]["enabled"] is True
    assert sections[0]["data"]["name"] == "Ada"
    assert all(section["data"] == [] for section in sections[1:])


def test_ready_status_keeps_draft_identity_independent_of_capability_expiry():
    now = datetime.now(timezone.utc)
    session = TailoringSession(
        id="session",
        user_id="user",
        application_id="application",
        cv_id=None,
        draft_cv_id="draft",
        code_hash="code-hash",
        status="draft_ready",
        expires_at=now - timedelta(minutes=1),
        created_at=now - timedelta(hours=2),
        updated_at=now,
        attempts=1,
        result={"draft_cv_id": "draft"},
    )

    status = TailoringService._status_response(session)
    assert status.status == "draft_ready"
    assert status.draft_cv_id == "draft"


def test_historical_v8_status_with_editorial_result_remains_readable():
    now = datetime.now(timezone.utc)
    historical_editorial_review = {
        "review_version": "aergia-editorial-review-v2",
        "evaluation_id": "evaluation_0123456789abcdef",
        "candidate_hash": "b" * 64,
        "findings": [],
    }
    session = TailoringSession(
        id="legacy-session",
        user_id="user",
        application_id="application",
        code_hash="code-hash",
        protocol_version=8,
        status="draft_ready",
        draft_cv_id="draft",
        expires_at=now,
        created_at=now,
        updated_at=now,
        attempts=1,
        result={
            "protocol_version": 8,
            "draft_cv_id": "draft",
            "evaluation_id": "evaluation_0123456789abcdef",
            "candidate_hash": "b" * 64,
            "editorial_review": historical_editorial_review,
        },
    )

    status = TailoringService._status_response(session)

    assert status.protocol_version == 8
    assert status.result["protocol_version"] == 8
    assert status.result["editorial_review"] == historical_editorial_review
    assert PROTOCOL_VERSION == 10


def test_application_cv_link_is_part_of_the_context_freshness_snapshot():
    app_before = SimpleNamespace(
        id="application",
        cv_id="source-cv",
        company="Example",
        role="Engineer",
        job_url=None,
        job_description="Build APIs",
    )
    app_after = SimpleNamespace(**{**vars(app_before), "cv_id": "new-cv"})

    assert _application_context_snapshot(app_before)["linked_cv_id"] == "source-cv"
    assert _application_context_snapshot(app_before) != _application_context_snapshot(app_after)
