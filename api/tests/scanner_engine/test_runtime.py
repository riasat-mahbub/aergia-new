"""CPU-only tests for the scanner2 production runtime assembly."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import Settings
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import EvidenceStatus
from app.scanner.engine.judges import Judgment
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.contracts import ConceptSpan, ModelDescriptor
from app.scanner.engine.pipeline import PipelineResult
from app.scanner.engine.runtime import (
    artifact_digest,
    build_scanner2_pipeline,
    scanner2_runtime_version,
)

_JD = "Requirements:\n- Experience with Python and Docker\n"
_CV: dict[str, Any] = {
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
                            "runs": [{"text": "Built Python services"}],
                        }
                    ],
                }
            ],
        }
    ]
}


class _StubJudge:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def assess(self, premise: str, hypothesis: str) -> Judgment:
        self.calls.append((premise, hypothesis))
        return Judgment(EvidenceStatus.NOT_EVIDENCED, None)


def _python_span(jd: str) -> ConceptSpan:
    start = jd.index("Python")
    return ConceptSpan(
        text="Python",
        start=start,
        end=start + len("Python"),
        confidence=0.9,
    )


def test_artifact_digest_missing_dir(tmp_path: Path) -> None:
    assert artifact_digest(tmp_path / "missing") == ""


def test_artifact_digest_stable(tmp_path: Path) -> None:
    (tmp_path / "metadata.json").write_text('{"labels": []}', encoding="utf-8")
    heads = tmp_path / "heads.pt"
    heads.write_bytes(b"first-heads-payload")

    first = artifact_digest(tmp_path)
    second = artifact_digest(tmp_path)

    assert first == second
    assert len(first) == 16

    heads.write_bytes(b"second-heads-payload")

    assert artifact_digest(tmp_path) != first


def test_build_pipeline_with_overrides(tmp_path: Path) -> None:
    settings = Settings(
        scanner2_classifier_model="stub/local-classifier",
        scanner2_classifier_dir=str(tmp_path / "missing-classifier"),
        scanner2_nli_dir=str(tmp_path / "missing-nli"),
        scanner2_embedding_model="",
    )

    def classifier_loader(descriptor: ModelDescriptor) -> FakeObligationClassifier:
        assert descriptor.kind == "classifier"
        return FakeObligationClassifier(
            [
                (
                    "python",
                    {
                        "candidate_facing": True,
                        "confidence": 0.9,
                        "importance": RequirementImportance.REQUIRED,
                        "family": RequirementFamily.TECHNICAL_SKILL,
                        "concept_spans": [_python_span(_JD)],
                    },
                )
            ]
        )

    judge = _StubJudge()
    pipeline = build_scanner2_pipeline(
        settings,
        classifier_model_loader=classifier_loader,
        judge_factory=lambda: judge,
    )

    result = pipeline.scan(_JD, _CV)

    assert isinstance(result, PipelineResult)
    assert result.extraction.status == "evaluated"
    assert [requirement.id for requirement in result.extraction.requirements] == [
        "req-001"
    ]
    assert result.semantic.status.value == "evaluated"
    assert judge.calls


def test_runtime_version_format(tmp_path: Path) -> None:
    settings = Settings(
        scanner2_classifier_dir=str(tmp_path / "classifier"),
        scanner2_nli_dir=str(tmp_path / "nli"),
        scanner2_embedding_revision="abcdef1234567890",
    )

    version = scanner2_runtime_version(settings)

    assert version.startswith("scanner2-runtime-v1;clf=")
    assert ";nli=" in version
    assert version.endswith(";emb=abcdef12")


def test_auto_availability_from_metadata(tmp_path: Path) -> None:
    classifier_dir = tmp_path / "classifier"
    classifier_dir.mkdir()
    (classifier_dir / "metadata.json").write_text(
        json.dumps(
            {
                "labels": {
                    "facing": ["false", "true"],
                    "importance": ["required", "preferred", "unknown"],
                    "family": ["technical_skill", "other"],
                    "span": ["O", "B", "I"],
                }
            }
        ),
        encoding="utf-8",
    )
    (classifier_dir / "heads.pt").write_bytes(b"dummy-heads-payload")

    seen: list[ModelDescriptor] = []

    def classifier_loader(descriptor: ModelDescriptor) -> FakeObligationClassifier:
        seen.append(descriptor)
        return FakeObligationClassifier([])

    settings = Settings(
        scanner2_classifier_model="",
        scanner2_classifier_dir=str(classifier_dir),
        scanner2_nli_dir=str(tmp_path / "missing-nli"),
        scanner2_embedding_model="",
    )

    build_scanner2_pipeline(
        settings,
        classifier_model_loader=classifier_loader,
        judge_factory=_StubJudge,
    )

    assert seen
    assert seen[0].kind == "classifier"
    assert seen[0].name == "local:" + str(classifier_dir)
    assert seen[0].revision == artifact_digest(classifier_dir)
    assert len(seen[0].revision) == 16


def test_config_defaults() -> None:
    settings = Settings()

    assert settings.scanner2_classifier_dir == "models/scanner2/classifier"
    assert settings.scanner2_nli_dir == "models/scanner2/nli"
