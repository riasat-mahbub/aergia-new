"""Scanner engine end-to-end pipeline: extraction → evidence indexes → matching → scoring. Production wiring happens at cutover (post-training)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.scanner.requirements import RequirementExtraction
from app.scanner.results import AnalysisStatus, SemanticAnalysis
from app.scanner.scoring import score_semantic_analysis
from app.scanner.engine.constraint_evaluator import DeterministicConstraintEvaluator
from app.scanner.engine.contracts import (
    Adjudicator,
    CandidateEvidenceIndex,
    EvidenceRetriever,
    ObligationClassifier,
)
from app.scanner.engine.evidence_index import build_evidence_index
from app.scanner.engine.extractor import Scanner2Extractor
from app.scanner.engine.matcher import ConstraintEvaluator, Scanner2Matcher, document_index

PIPELINE_VERSION = "scanner2-pipeline-v1"


@dataclass(frozen=True, slots=True)
class PipelineResult:
    extraction: RequirementExtraction
    semantic: SemanticAnalysis
    document_index: CandidateEvidenceIndex
    library_index: CandidateEvidenceIndex | None
    warnings: list[str]


class Scanner2Pipeline:
    def __init__(
        self,
        classifier: ObligationClassifier,
        retriever: EvidenceRetriever,
        adjudicator: Adjudicator,
        *,
        constraint_evaluator: ConstraintEvaluator | None = None,
        top_k: int = 3,
        extractor_version: str | None = None,
    ) -> None:
        self._classifier = classifier
        self._retriever = retriever
        self._adjudicator = adjudicator
        self._constraint_evaluator = (
            constraint_evaluator
            if constraint_evaluator is not None
            else DeterministicConstraintEvaluator()
        )
        self._top_k = top_k
        self._extractor_version = extractor_version

    @property
    def classifier(self) -> ObligationClassifier:
        return self._classifier

    @property
    def retriever(self) -> EvidenceRetriever:
        return self._retriever

    @property
    def adjudicator(self) -> Adjudicator:
        return self._adjudicator

    @property
    def constraint_evaluator(self) -> ConstraintEvaluator | None:
        return self._constraint_evaluator

    @property
    def top_k(self) -> int:
        return self._top_k

    @property
    def extractor_version(self) -> str | None:
        return self._extractor_version

    def scan(
        self,
        job_description: str,
        cv: object,
        *,
        library_entries: Sequence[Mapping[str, object]] | None = None,
    ) -> PipelineResult:
        extractor = Scanner2Extractor(
            self._classifier, extractor_version=self._extractor_version
        )
        extraction = extractor.extract(job_description)

        if extraction.status == "failed":
            return PipelineResult(
                extraction=extraction,
                semantic=SemanticAnalysis(
                    status=AnalysisStatus.FAILED,
                    requirements=[],
                    evidence=[],
                ),
                document_index=document_index(cv),
                library_index=None,
                warnings=list(extraction.warnings),
            )

        library_index: CandidateEvidenceIndex | None = None
        library_warnings: list[str] = []
        if library_entries:
            built = build_evidence_index(library_entries)
            library_index = built.index
            library_warnings = list(built.warnings)

        matcher = Scanner2Matcher(
            self._retriever,
            self._adjudicator,
            top_k=self._top_k,
            constraint_evaluator=self._constraint_evaluator,
        )
        semantic = matcher.evaluate(
            extraction.requirements,
            cv,
            library_index=library_index,
        )
        summary = score_semantic_analysis(semantic, extraction.requirements)
        semantic = semantic.model_copy(update={"summary": summary})

        return PipelineResult(
            extraction=extraction,
            semantic=semantic,
            document_index=document_index(cv),
            library_index=library_index,
            warnings=[*extraction.warnings, *library_warnings],
        )


__all__ = ["PIPELINE_VERSION", "PipelineResult", "Scanner2Pipeline"]
