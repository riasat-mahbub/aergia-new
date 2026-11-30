"""CPU-only integration tests for ScannerService's scanner2 mode switch."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import app.config as config_module

from app.config import Settings
from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import AnalysisStatus, EvidenceStatus, ScoreStatus
from app.scanner.service import MATCHER_VERSION, ScannerService
from app.scanner2.adjudication import FakeAdjudicator
from app.scanner2.classifier import FakeObligationClassifier
from app.scanner2.contracts import ConceptSpan
from app.scanner2.extractor import Scanner2Extractor
from app.scanner2.pipeline import Scanner2Pipeline
from app.scanner2.retrieval import HybridRetriever
from app.scanner2.runtime import scanner2_runtime_version

_SCANNER2_JD = "Requirements:\n- Experience with Python and Docker\n"
_SCANNER2_TWO_JD = "Requirements:\n- Experience with Python\n- Experience with Docker\n"
_LEGACY_JD = "What You Bring\nFamiliarity with Python."


class _LegacyExtractor:
    def extract(self, job_description: str):
        return extract_requirements_from_entities(job_description, {"entities": {}})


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


def _settings(mode: str) -> Settings:
    return Settings(scanner2_mode=mode)


def _use_settings(monkeypatch, settings: Settings) -> None:
    monkeypatch.setattr(config_module, "get_settings", lambda: settings)


class _ShadowStub:
    def __init__(self, extraction, statuses, *, job_fit: float, scorable_fraction: float) -> None:
        self.extraction = extraction
        self.statuses = statuses
        self.job_fit = job_fit
        self.scorable_fraction = scorable_fraction
        self.calls = 0

    def scan(self, job_description: str, cv: object) -> SimpleNamespace:
        self.calls += 1
        evaluations = [SimpleNamespace(status=status) for status in self.statuses]
        return SimpleNamespace(
            extraction=self.extraction,
            semantic=SimpleNamespace(
                summary=SimpleNamespace(
                    job_fit=self.job_fit,
                    scorable_fraction=self.scorable_fraction,
                ),
                requirements=evaluations,
            ),
        )


class _FailingPipeline:
    def scan(self, job_description: str, cv: object) -> SimpleNamespace:
        raise RuntimeError("scanner2 unavailable")


def test_off_mode_unchanged(monkeypatch) -> None:
    settings = _settings("off")
    _use_settings(monkeypatch, settings)

    def factory():
        raise AssertionError("scanner2 factory must not be called in off mode")

    service = ScannerService(extractor=_LegacyExtractor(), scanner2_factory=factory)
    extraction = service.extract_requirements(_LEGACY_JD)

    result = service.scan_with_extraction(_LEGACY_JD, _cv(), extraction)

    assert result.scanner2_shadow is None
    assert result.versions.matcher_version == MATCHER_VERSION
    assert result.semantic.status is AnalysisStatus.EVALUATED


def test_on_mode_uses_scanner2(monkeypatch) -> None:
    settings = _settings("on")
    _use_settings(monkeypatch, settings)
    pipeline = _fake_pipeline(_SCANNER2_JD)
    service = ScannerService(
        extractor=_LegacyExtractor(), scanner2_factory=lambda: pipeline
    )
    extraction = _scanner2_extraction(_SCANNER2_JD)

    result = service.scan_with_extraction(_SCANNER2_JD, _cv(), extraction)

    assert result.semantic.status is AnalysisStatus.EVALUATED
    assert [item.requirement_id for item in result.semantic.requirements] == [
        requirement.id for requirement in extraction.requirements
    ]
    assert all(
        item.status is EvidenceStatus.NOT_EVIDENCED
        for item in result.semantic.requirements
    )
    assert result.versions.matcher_version == scanner2_runtime_version(settings)
    assert result.lexical.terms
    assert result.lexical.summary is not None
    assert result.presentation_quality.status is AnalysisStatus.EVALUATED
    assert result.scanner2_shadow is None


def test_on_mode_scan_uses_scanner2_extraction(monkeypatch) -> None:
    settings = _settings("on")
    _use_settings(monkeypatch, settings)
    pipeline = _fake_pipeline(_SCANNER2_JD)
    service = ScannerService(
        extractor=_LegacyExtractor(), scanner2_factory=lambda: pipeline
    )

    result = service.scan(_SCANNER2_JD, _cv())

    assert result.requirement_extraction.extractor_version.startswith(
        "scanner2-extractor"
    )
    assert result.versions.matcher_version == scanner2_runtime_version(settings)


def test_shadow_mode_populates_summary(monkeypatch) -> None:
    settings = _settings("shadow")
    _use_settings(monkeypatch, settings)
    shadow_extraction = _scanner2_extraction(_SCANNER2_TWO_JD)
    stub = _ShadowStub(
        shadow_extraction,
        [EvidenceStatus.SUPPORTED, EvidenceStatus.PARTIAL],
        job_fit=0.61,
        scorable_fraction=0.8,
    )
    service = ScannerService(
        extractor=_LegacyExtractor(), scanner2_factory=lambda: stub
    )
    extraction = service.extract_requirements(_LEGACY_JD)

    result = service.scan_with_extraction(_LEGACY_JD, _cv(), extraction)

    assert stub.calls == 1
    assert result.scanner2_shadow is not None
    shadow = result.scanner2_shadow
    assert shadow.versions == scanner2_runtime_version(settings)
    assert shadow.requirement_count == len(shadow_extraction.requirements) == 2
    assert shadow.status_counts == {"supported": 1, "partial": 1}
    assert shadow.job_fit == 0.61
    assert shadow.scorable_fraction == 0.8
    assert shadow.elapsed_ms >= 0

    # The primary semantic branch still comes from the legacy matcher.
    assert result.versions.matcher_version == MATCHER_VERSION
    assert [item.requirement_id for item in result.semantic.requirements] == [
        requirement.id for requirement in extraction.requirements
    ]


def test_partial_extraction_withholds_score_on_scanner2_path(monkeypatch) -> None:
    settings = _settings("on")
    _use_settings(monkeypatch, settings)
    pipeline = _fake_pipeline(_SCANNER2_TWO_JD)
    service = ScannerService(
        extractor=_LegacyExtractor(), scanner2_factory=lambda: pipeline
    )
    extraction = _scanner2_extraction(_SCANNER2_TWO_JD, max_requirements=1)

    assert extraction.status == "partial"
    result = service.scan_with_extraction(_SCANNER2_TWO_JD, _cv(), extraction)

    assert result.semantic.summary is not None
    assert result.semantic.summary.status is ScoreStatus.UNAVAILABLE
    assert result.semantic.summary.job_fit is None
    assert result.semantic.uncertainty_reason == "processing_limit"


def test_shadow_failure_is_silent(monkeypatch) -> None:
    settings = _settings("shadow")
    _use_settings(monkeypatch, settings)
    service = ScannerService(
        extractor=_LegacyExtractor(), scanner2_factory=_FailingPipeline
    )
    extraction = service.extract_requirements(_LEGACY_JD)

    result = service.scan_with_extraction(_LEGACY_JD, _cv(), extraction)

    assert result.scanner2_shadow is None
    assert result.semantic.status is AnalysisStatus.EVALUATED
    assert result.versions.matcher_version == MATCHER_VERSION
