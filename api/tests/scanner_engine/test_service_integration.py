"""CPU-only integration tests for ScannerService's unconditional scanner2 path."""

from __future__ import annotations

from typing import Any

import app.config as config_module

from app.config import Settings
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import AnalysisStatus, EvidenceStatus, ScoreStatus
from app.scanner.service import ScannerService
from app.scanner.engine.adjudication import FakeAdjudicator
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.contracts import ConceptSpan
from app.scanner.engine.extractor import Scanner2Extractor
from app.scanner.engine.pipeline import Scanner2Pipeline
from app.scanner.engine.retrieval import HybridRetriever
from app.scanner.engine.runtime import scanner2_runtime_version

_SCANNER2_JD = "Requirements:\n- Experience with Python and Docker\n"
_SCANNER2_TWO_JD = "Requirements:\n- Experience with Python\n- Experience with Docker\n"


def _find(text: str, substring: str) -> int:
    return text.index(substring)


def _span(jd: str, text: str) -> ConceptSpan:
    start = _find(jd, text)
    return ConceptSpan(text=text, start=start, end=start + len(text), confidence=0.9)


def _rules(jd: str) -> list[tuple[str, dict[str, object]]]:
    return [
        (
            "python",
            {
                "candidate_facing": True,
                "confidence": 0.9,
                "importance": RequirementImportance.REQUIRED,
                "family": RequirementFamily.TECHNICAL_SKILL,
                "concept_spans": [_span(jd, "Python"), _span(jd, "Docker")],
            },
        ),
        (
            "docker",
            {
                "candidate_facing": True,
                "confidence": 0.9,
                "importance": RequirementImportance.REQUIRED,
                "family": RequirementFamily.TECHNICAL_SKILL,
                "concept_spans": [_span(jd, "Docker")],
            },
        ),
    ]


def _scanner2_extraction(jd: str, *, max_requirements: int = 100):
    classifier = FakeObligationClassifier(_rules(jd))
    return Scanner2Extractor(classifier, max_requirements=max_requirements).extract(jd)


def _fake_pipeline(jd: str) -> Scanner2Pipeline:
    return Scanner2Pipeline(
        FakeObligationClassifier(_rules(jd)),
        HybridRetriever(),
        FakeAdjudicator({}),
    )


def _cv() -> dict[str, Any]:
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
                        "fields": [
                            {
                                "key": "description",
                                "runs": [
                                    {"text": "Built Python services and Docker deployments"}
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }


def _use_settings(monkeypatch) -> Settings:
    settings = Settings()
    monkeypatch.setattr(config_module, "get_settings", lambda: settings)
    return settings


def test_scan_uses_scanner2_extraction_and_matcher(monkeypatch) -> None:
    settings = _use_settings(monkeypatch)
    pipeline = _fake_pipeline(_SCANNER2_JD)
    service = ScannerService(scanner2_factory=lambda: pipeline)

    result = service.scan(_SCANNER2_JD, _cv())

    assert result.requirement_extraction.extractor_version.startswith(
        "scanner2-extractor"
    )
    assert result.semantic.status is AnalysisStatus.EVALUATED
    assert [item.requirement_id for item in result.semantic.requirements] == [
        requirement.id for requirement in result.requirement_extraction.requirements
    ]
    assert all(
        item.status is EvidenceStatus.NOT_EVIDENCED
        for item in result.semantic.requirements
    )
    assert result.versions.matcher_version == scanner2_runtime_version(settings)
    assert result.lexical.terms
    assert result.lexical.summary is not None
    assert result.presentation_quality.status is AnalysisStatus.EVALUATED


def test_frozen_scanner2_extraction_uses_scanner2_matcher(monkeypatch) -> None:
    settings = _use_settings(monkeypatch)
    pipeline = _fake_pipeline(_SCANNER2_JD)
    service = ScannerService(scanner2_factory=lambda: pipeline)
    extraction = _scanner2_extraction(_SCANNER2_JD)

    result = service.scan_with_extraction(_SCANNER2_JD, _cv(), extraction)

    assert result.semantic.status is AnalysisStatus.EVALUATED
    assert [item.requirement_id for item in result.semantic.requirements] == [
        requirement.id for requirement in extraction.requirements
    ]
    assert result.versions.matcher_version == scanner2_runtime_version(settings)


def test_partial_extraction_withholds_score(monkeypatch) -> None:
    _use_settings(monkeypatch)
    pipeline = _fake_pipeline(_SCANNER2_TWO_JD)
    service = ScannerService(scanner2_factory=lambda: pipeline)
    extraction = _scanner2_extraction(_SCANNER2_TWO_JD, max_requirements=1)

    assert extraction.status == "partial"
    result = service.scan_with_extraction(_SCANNER2_TWO_JD, _cv(), extraction)

    assert result.semantic.summary is not None
    assert result.semantic.summary.status is ScoreStatus.UNAVAILABLE
    assert result.semantic.summary.job_fit is None
    assert result.semantic.uncertainty_reason == "processing_limit"


def test_failed_extraction_yields_failed_semantic(monkeypatch) -> None:
    _use_settings(monkeypatch)
    pipeline = _fake_pipeline(_SCANNER2_JD)
    service = ScannerService(scanner2_factory=lambda: pipeline)
    extraction = _scanner2_extraction(_SCANNER2_JD).model_copy(
        update={"status": "failed", "requirements": []}
    )

    result = service.scan_with_extraction(_SCANNER2_JD, _cv(), extraction)

    assert result.semantic.status is AnalysisStatus.FAILED
    assert result.semantic.uncertainty_reason == "processing_failed"
