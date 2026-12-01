from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any

from app.scanner.cv_text import flatten_cv_text
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import (
    AnalysisStatus,
    EvidenceStatus,
    ScoreStatus,
)
from app.scanner.engine.adjudication import FakeAdjudicator
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.contracts import AdjudicationVerdict, ConceptSpan
from app.scanner.engine.evidence_index import build_evidence_index
from app.scanner.engine.matcher import document_index
from app.scanner.engine.pipeline import Scanner2Pipeline
from app.scanner.engine.retrieval import HybridRetriever

_JD = (
    "Requirements:\n"
    "- Experience with Python and Docker\n"
    "- Bachelor's degree in Computer Science\n"
    "Nice to have:\n"
    "- Familiarity with Kubernetes"
)

_EXPERIENCE_STATEMENT = "Built Python services and Docker deployments"
_DEGREE_STATEMENT = "Bachelor of Computer Science"


def _find(text: str, substring: str, occurrence: int = 0) -> int:
    start = -1
    for _ in range(occurrence + 1):
        start = text.index(substring, start + 1)
    return start


def _concept(jd: str, text: str, *, confidence: float = 0.9) -> ConceptSpan:
    start = _find(jd, text)
    return ConceptSpan(
        text=text,
        start=start,
        end=start + len(text),
        confidence=confidence,
    )


def _candidate(overrides: dict[str, object] | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "candidate_facing": True,
        "confidence": 0.9,
        "importance": RequirementImportance.REQUIRED,
        "family": RequirementFamily.TECHNICAL_SKILL,
    }
    if overrides:
        payload.update(overrides)
    return payload


def _classifier(jd: str) -> FakeObligationClassifier:
    return FakeObligationClassifier(
        [
            (
                "python",
                _candidate(
                    {
                        "concept_spans": [
                            _concept(jd, "Python"),
                            _concept(jd, "Docker"),
                        ]
                    }
                ),
            ),
            (
                "bachelor",
                _candidate(
                    {
                        "family": RequirementFamily.EDUCATION,
                        "concept_spans": [
                            _concept(jd, "Bachelor's degree in Computer Science")
                        ],
                    }
                ),
            ),
            (
                "kubernetes",
                _candidate(
                    {
                        "importance": RequirementImportance.PREFERRED,
                        "concept_spans": [_concept(jd, "Kubernetes")],
                    }
                ),
            ),
        ]
    )


def _field(key: str, text: str) -> dict[str, Any]:
    return {"key": key, "runs": [{"text": text}]}


def _cv_fixture() -> dict[str, Any]:
    return {
        "sections": [
            {
                "id": "experience-1",
                "type": "experience",
                "enabled": True,
                "fields": [],
                "entries": [
                    {
                        "id": "job-0",
                        "fields": [_field("description", _EXPERIENCE_STATEMENT)],
                    }
                ],
            },
            {
                "id": "education-1",
                "type": "education",
                "enabled": True,
                "fields": [_field("degree", _DEGREE_STATEMENT)],
                "entries": [],
            },
        ]
    }


def _scripted_verdict(claim_id: str, status: EvidenceStatus) -> AdjudicationVerdict:
    return AdjudicationVerdict(
        claim_id=claim_id,
        status=status,
        quote="evidence"
        if status
        in {
            EvidenceStatus.SUPPORTED,
            EvidenceStatus.PARTIAL,
            EvidenceStatus.CONFLICTING,
        }
        else "",
        confidence=0.9 if status is EvidenceStatus.SUPPORTED else 0.0,
        reason="test",
    )


def _claims_by_statement(cv: object) -> dict[str, str]:
    return {claim.statement: claim.id for claim in document_index(cv).claims}


def _pipeline(jd: str, adjudicator: Any) -> Scanner2Pipeline:
    return Scanner2Pipeline(_classifier(jd), HybridRetriever(), adjudicator)


def test_end_to_end_score_available() -> None:
    cv = _cv_fixture()
    claims = _claims_by_statement(cv)
    adjudicator = FakeAdjudicator(
        {
            claims[_EXPERIENCE_STATEMENT]: _scripted_verdict(
                claims[_EXPERIENCE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
            claims[_DEGREE_STATEMENT]: _scripted_verdict(
                claims[_DEGREE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
        }
    )

    result = _pipeline(_JD, adjudicator).scan(_JD, cv)

    assert result.extraction.status == "evaluated"
    summary = result.semantic.summary
    assert summary is not None
    assert summary.status is ScoreStatus.AVAILABLE
    assert summary.job_fit is not None
    assert summary.supported_requirement_count is not None
    assert summary.supported_requirement_count >= 2

    field_paths = {field.field_path for field in flatten_cv_text(cv)}
    assert result.semantic.evidence
    for evidence in result.semantic.evidence:
        for location in evidence.locations:
            assert location.field_path in field_paths


def test_extraction_contract_preserved() -> None:
    cv = _cv_fixture()
    result = _pipeline(_JD, FakeAdjudicator({})).scan(_JD, cv)

    assert [requirement.id for requirement in result.extraction.requirements] == [
        "req-001",
        "req-002",
        "req-003",
    ]
    assert (
        result.extraction.source_hash
        == hashlib.sha256(_JD.encode("utf-8")).hexdigest()
    )
    for requirement in result.extraction.requirements:
        source = requirement.source
        assert source.original_text == _JD[source.source_start : source.source_end]


def test_library_entries_flow_through() -> None:
    cv = _cv_fixture()
    library_entries = [
        {
            "id": "lib-1",
            "kind": "experience",
            "payload": [{"description": "Operated Docker clusters in production."}],
        }
    ]
    library_claims = build_evidence_index(library_entries).index.claims
    (library_claim,) = [
        claim for claim in library_claims if "Docker" in claim.statement
    ]

    claims = _claims_by_statement(cv)
    adjudicator = FakeAdjudicator(
        {
            claims[_EXPERIENCE_STATEMENT]: _scripted_verdict(
                claims[_EXPERIENCE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
            claims[_DEGREE_STATEMENT]: _scripted_verdict(
                claims[_DEGREE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
            library_claim.id: _scripted_verdict(
                library_claim.id, EvidenceStatus.SUPPORTED
            ),
        }
    )

    result = _pipeline(_JD, adjudicator).scan(
        _JD, cv, library_entries=library_entries
    )

    assert result.library_index is not None
    library_locations = [
        location
        for evidence in result.semantic.evidence
        for location in evidence.locations
        if location.field_path == "experience.rows[0].description"
    ]
    assert library_locations
    assert all(location.entry_id == "lib-1" for location in library_locations)


class _ExplodingAdjudicator:
    def adjudge(
        self,
        hypothesis: str,
        claims: Sequence[object],
        *,
        index: object,
    ) -> list[object]:
        raise AssertionError("adjudicator must not be called")


def test_failed_extraction_short_circuits() -> None:
    pipeline = Scanner2Pipeline(
        FakeObligationClassifier([]),
        HybridRetriever(),
        _ExplodingAdjudicator(),  # type: ignore[arg-type]
    )

    result = pipeline.scan("   ", _cv_fixture())

    assert result.extraction.status == "failed"
    assert result.semantic.status is AnalysisStatus.FAILED
    assert result.library_index is None


def test_deterministic() -> None:
    cv = _cv_fixture()
    claims = _claims_by_statement(cv)
    adjudicator = FakeAdjudicator(
        {
            claims[_EXPERIENCE_STATEMENT]: _scripted_verdict(
                claims[_EXPERIENCE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
            claims[_DEGREE_STATEMENT]: _scripted_verdict(
                claims[_DEGREE_STATEMENT], EvidenceStatus.SUPPORTED
            ),
        }
    )
    pipeline = _pipeline(_JD, adjudicator)

    first = pipeline.scan(_JD, cv)
    second = pipeline.scan(_JD, cv)

    assert first.extraction.model_dump_json() == second.extraction.model_dump_json()
    assert first.semantic.model_dump_json() == second.semantic.model_dump_json()


def test_warnings_collected() -> None:
    jd = "Python required.\nWe build great products."
    bad_span = ConceptSpan(text="Python", start=100, end=106, confidence=0.9)
    classifier = FakeObligationClassifier(
        [("python", _candidate({"concept_spans": [bad_span]}))]
    )
    pipeline = Scanner2Pipeline(classifier, HybridRetriever(), FakeAdjudicator({}))

    result = pipeline.scan(jd, _cv_fixture())

    assert any(
        warning.startswith("classification_invalid:") for warning in result.warnings
    )
