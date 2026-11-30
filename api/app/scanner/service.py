"""Composition root for the independent scanner analyses."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Protocol

from pydantic import ValidationError

from app.scanner.analysis_links import link_lexical_semantic_support
from app.scanner.ats_guidance import ATS_GUIDANCE_VERSION, analyze_ats_guidance
from app.scanner.extraction import ScannerRequirementExtractor
from app.scanner.lexical import analyze_lexical_visibility
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.semantic_evidence import EvidenceJudge, configured_shadow_judge, evaluate_shadow, shadow_version
from app.scanner.pdf_recovery import PDF_ANALYSIS_VERSION, analyze_pdf_recovery
from app.scanner.quality import QUALITY_VERSION, analyze_presentation_quality
from app.scanner.requirements import RequirementExtraction
from app.scanner.results import (
    AnalysisStatus,
    ScanInputFingerprints,
    ScanResult,
    Scanner2ShadowSummary,
    SemanticAnalysis,
    ScoreStatus,
    ScannerVersions,
)
from app.scanner.scoring import (
    CLASSIFICATION_WARNING_VERSION,
    LEXICAL_SCORE_VERSION,
    PDF_SCORE_VERSION,
    SEMANTIC_SCORE_VERSION,
    score_lexical_analysis,
    score_pdf_recovery,
    score_semantic_analysis,
)
from app.services.requirement_extractor import RequirementExtractionError

if TYPE_CHECKING:
    from app.config import Settings
    from app.scanner2.pipeline import Scanner2Pipeline

MATCHER_VERSION = "job-fit-v8"
LEXICAL_VERSION = "ats-lexical-v7"
SCANNER2_EXTRACTOR_PREFIX = "scanner2-extractor"
# Bump when renderer code changes in a way that can alter PDF output while
# the canonical CV payload and template manifest remain unchanged.
PDF_RENDERER_VERSION = "aergia-pdf-render-v10"


class RequirementExtractor(Protocol):
    def extract(self, job_description: str) -> RequirementExtraction: ...


def canonicalize_scanner_cv(value: object) -> dict[str, object]:
    """Return the document payload consumed by scanner branches.

    CV ORM objects and tailoring candidates expose different metadata (IDs,
    revisions, descriptions, and lifecycle fields).  Scanner fingerprints
    must describe the document itself, so only the renderer inputs are kept.
    """

    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")  # type: ignore[union-attr]
    elif hasattr(value, "sections"):
        value = {
            "sections": getattr(value, "sections"),
            "template_id": getattr(value, "template_id", None),
            "customizations": getattr(value, "customizations", None),
        }
    elif isinstance(value, Mapping):
        value = dict(value)
    if not isinstance(value, Mapping):
        raise TypeError("cv must be a CV mapping or object")
    def strip_none(item: object) -> object:
        if isinstance(item, Mapping):
            return {key: strip_none(child) for key, child in item.items() if child is not None}
        if isinstance(item, list):
            return [strip_none(child) for child in item]
        return item

    return {
        "sections": strip_none(value.get("sections") or []),
        "template_id": value.get("template_id"),
        "customizations": strip_none(value.get("customizations") or {}),
    }


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        canonicalize_scanner_cv(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def scanner_versions_for_extraction(extraction: RequirementExtraction) -> ScannerVersions:
    """Build the complete scanner version set for a frozen extraction."""

    return ScannerVersions(
        extractor_version=extraction.extractor_version,
        matcher_version=MATCHER_VERSION,
        lexical_version=LEXICAL_VERSION,
        quality_version=QUALITY_VERSION,
        pdf_analysis_version=PDF_ANALYSIS_VERSION,
        semantic_score_version=SEMANTIC_SCORE_VERSION,
        lexical_score_version=LEXICAL_SCORE_VERSION,
        pdf_score_version=PDF_SCORE_VERSION,
        classification_warning_version=CLASSIFICATION_WARNING_VERSION,
        ats_guidance_version=ATS_GUIDANCE_VERSION,
        semantic_shadow_version=shadow_version(configured_shadow_judge()),
    )


def fingerprint_scan_inputs(
    job_description: str,
    cv: object,
    *,
    pdf_bytes: bytes | None = None,
    render_manifest: object | None = None,
) -> ScanInputFingerprints:
    """Return stable fingerprints for the inputs consumed by scanner branches."""

    if not job_description or not job_description.strip():
        raise ValueError("job_description must not be blank")
    if cv is None:
        raise ValueError("cv must be provided")
    render_input = {
        "cv": canonicalize_scanner_cv(cv),
        "manifest": render_manifest,
        "renderer_version": PDF_RENDERER_VERSION,
    }
    render_bytes = json.dumps(
        render_input,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return ScanInputFingerprints(
        job_description_sha256=_sha256(job_description.encode("utf-8")),
        cv_content_sha256=_sha256(_canonical_json(cv)),
        pdf_sha256=_sha256(pdf_bytes) if pdf_bytes else None,
        render_input_sha256=_sha256(render_bytes),
    )


class ScannerService:
    """Run requirement, semantic, lexical, presentation, and PDF analyses."""

    def __init__(
        self,
        extractor: RequirementExtractor | None = None,
        *,
        shadow_judge: EvidenceJudge | None = None,
        scanner2_factory: Callable[[], Scanner2Pipeline] | None = None,
    ) -> None:
        self.extractor = extractor or ScannerRequirementExtractor()
        self.shadow_judge = shadow_judge or configured_shadow_judge()
        self._scanner2_factory = scanner2_factory
        self._scanner2_pipeline_instance: Scanner2Pipeline | None = None
        self._scanner2_pipeline_resolved = False

    def _scanner2_settings(self) -> Settings:
        from app.config import get_settings

        return get_settings()

    def _scanner2_mode(self) -> str:
        return self._scanner2_settings().scanner2_mode

    def _scanner2_pipeline(self) -> Scanner2Pipeline | None:
        """Resolve the scanner2 pipeline lazily; never load models in off mode."""

        if not self._scanner2_pipeline_resolved:
            self._scanner2_pipeline_resolved = True
            settings = self._scanner2_settings()
            if settings.scanner2_mode == "off":
                self._scanner2_pipeline_instance = None
            elif self._scanner2_factory is not None:
                self._scanner2_pipeline_instance = self._scanner2_factory()
            else:
                from app.scanner2.runtime import build_scanner2_pipeline

                self._scanner2_pipeline_instance = build_scanner2_pipeline(settings)
        return self._scanner2_pipeline_instance

    def _scanner2_extraction(self, job_description: str) -> RequirementExtraction:
        """Extract requirements with the scanner2 classifier and shared error handling."""

        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        pipeline = self._scanner2_pipeline()
        if pipeline is None:
            raise RuntimeError("scanner2 pipeline is not available")
        from app.scanner2.extractor import Scanner2Extractor

        extractor_version = pipeline.extractor_version
        if extractor_version is None:
            from app.scanner2.runtime import artifact_digest

            settings = self._scanner2_settings()
            extractor_version = (
                f"{SCANNER2_EXTRACTOR_PREFIX}-v1@"
                f"{artifact_digest(settings.scanner2_classifier_dir) or 'unknown00'}"
            )

        # Reuse the pipeline's assembled classifier and resolved version.
        extractor = Scanner2Extractor(
            pipeline.classifier, extractor_version=extractor_version
        )
        try:
            return extractor.extract(job_description)
        except (RequirementExtractionError, ValidationError):
            return RequirementExtraction(
                status="failed",
                source_hash=_sha256(job_description.encode("utf-8")),
                extractor_version=extractor_version,
                warnings=["requirement_extraction_failed"],
            )

    def _scanner2_semantic(self, extraction: RequirementExtraction, cv: object) -> SemanticAnalysis:
        """Match a frozen scanner2 extraction through the pipeline's matcher path."""

        pipeline = self._scanner2_pipeline()
        if pipeline is None:
            raise RuntimeError("scanner2 pipeline is not available")
        from app.scanner2.matcher import Scanner2Matcher

        # Compose the same matcher pipeline.scan builds, so a frozen scanner2
        # extraction follows the identical retrieval/adjudication path.
        matcher = Scanner2Matcher(
            pipeline.retriever,
            pipeline.adjudicator,
            top_k=pipeline.top_k,
            constraint_evaluator=pipeline.constraint_evaluator,
        )
        return matcher.evaluate(extraction.requirements, cv)

    def _scanner2_shadow(self, job_description: str, cv: object) -> Scanner2ShadowSummary | None:
        """Run scanner2 beside the legacy path; any failure leaves no shadow."""

        try:
            pipeline = self._scanner2_pipeline()
            if pipeline is None:
                return None
            from app.scanner2.runtime import scanner2_runtime_version

            started = time.perf_counter()
            pipeline_result = pipeline.scan(job_description, cv)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            versions = scanner2_runtime_version(self._scanner2_settings())
        except Exception:
            return None
        summary = pipeline_result.semantic.summary
        status_counts: dict[str, int] = {}
        for evaluation in pipeline_result.semantic.requirements:
            key = evaluation.status.value
            status_counts[key] = status_counts.get(key, 0) + 1
        return Scanner2ShadowSummary(
            versions=versions,
            requirement_count=len(pipeline_result.extraction.requirements),
            status_counts=status_counts,
            job_fit=summary.job_fit if summary is not None else None,
            scorable_fraction=summary.scorable_fraction if summary is not None else 0.0,
            elapsed_ms=elapsed_ms,
        )

    def extract_requirements(self, job_description: str) -> RequirementExtraction:
        """Extract one versioned requirement interpretation for a job."""

        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        try:
            return self.extractor.extract(job_description)
        except (RequirementExtractionError, ValidationError):
            extractor_version = str(
                getattr(self.extractor, "extractor_version", "gliner2.5-structured-v3")
            )
            return RequirementExtraction(
                status="failed",
                source_hash=_sha256(job_description.encode("utf-8")),
                extractor_version=extractor_version,
                warnings=["requirement_extraction_failed"],
            )

    def scan(
        self,
        job_description: str,
        cv: object,
        *,
        pdf_bytes: bytes | None = None,
        render_manifest: object | None = None,
        as_of: date | None = None,
    ) -> ScanResult:
        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        if cv is None:
            raise ValueError("cv must be provided")

        extraction = (
            self._scanner2_extraction(job_description)
            if self._scanner2_mode() == "on"
            else self.extract_requirements(job_description)
        )
        return self.scan_with_extraction(
            job_description,
            cv,
            extraction,
            pdf_bytes=pdf_bytes,
            render_manifest=render_manifest,
            as_of=as_of,
        )

    def scan_with_extraction(
        self,
        job_description: str,
        cv: object,
        extraction: RequirementExtraction,
        *,
        pdf_bytes: bytes | None = None,
        render_manifest: object | None = None,
        as_of: date | None = None,
    ) -> ScanResult:
        """Evaluate a CV against an already-frozen requirement extraction.

        Tailoring sessions use this method so every preview and submission in
        one session shares the same model interpretation of the job.  The
        method deliberately does not call the extractor.
        """

        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        if cv is None:
            raise ValueError("cv must be provided")
        if not isinstance(extraction, RequirementExtraction):
            extraction = RequirementExtraction.model_validate(extraction)
        expected_source_hash = _sha256(job_description.encode("utf-8"))
        if extraction.source_hash != expected_source_hash:
            raise ValueError("requirement extraction does not match job description")
        scanner2_extraction = extraction.extractor_version.startswith(SCANNER2_EXTRACTOR_PREFIX)
        scanner2_mode = self._scanner2_mode()

        if extraction.status == "failed":
            semantic = SemanticAnalysis(
                status=AnalysisStatus.FAILED, uncertainty_reason="processing_failed",
                uncertainty_detail="The job requirements could not be processed. Rescan to try again.",
            )
        elif scanner2_extraction and scanner2_mode == "on":
            semantic = self._scanner2_semantic(extraction, cv)
        else:
            semantic = evaluate_semantic_coverage(extraction.requirements, cv, as_of=as_of)
        lexical = analyze_lexical_visibility(
            job_description,
            cv,
            requirements=extraction.requirements,
        )
        presentation = analyze_presentation_quality(cv)
        pdf_recovery = analyze_pdf_recovery(pdf_bytes, cv, render_manifest=render_manifest)
        summary = score_semantic_analysis(semantic, extraction.requirements)
        if extraction.status == "partial":
            # Do not present a fit percentage for an incomplete job. Other
            # independent analyses and the assessed rows remain available.
            summary = summary.model_copy(update={"status": ScoreStatus.UNAVAILABLE, "job_fit": None})
        semantic = semantic.model_copy(update={"summary": summary})
        if extraction.status == "partial":
            semantic = semantic.model_copy(update={
                "uncertainty_reason": "processing_limit",
                "uncertainty_detail": "Part of the job exceeded the scanner's processing limit. The fit score is withheld.",
            })
        lexical = link_lexical_semantic_support(lexical, extraction.requirements, semantic)
        lexical = lexical.model_copy(update={"summary": score_lexical_analysis(lexical)})
        pdf_recovery = pdf_recovery.model_copy(
            update={"summary": score_pdf_recovery(pdf_recovery)}
        )
        ats_guidance = analyze_ats_guidance(
            job_description,
            cv,
            extraction=extraction,
            semantic=semantic,
            lexical=lexical,
            pdf_recovery=pdf_recovery,
            render_manifest=render_manifest,
        )
        shadow = (
            evaluate_shadow(extraction.requirements, cv, judge=self.shadow_judge)
            if self.shadow_judge is not None and extraction.status != "failed" else None
        )
        versions = scanner_versions_for_extraction(extraction).model_copy(update={
            "semantic_shadow_version": shadow_version(self.shadow_judge),
        })
        if scanner2_extraction and scanner2_mode == "on":
            from app.scanner2.runtime import scanner2_runtime_version

            versions = versions.model_copy(update={
                "matcher_version": scanner2_runtime_version(self._scanner2_settings()),
            })
        result = ScanResult(
            created_at=datetime.now(timezone.utc),
            input_fingerprints=fingerprint_scan_inputs(
                job_description,
                cv,
                pdf_bytes=pdf_bytes,
                render_manifest=render_manifest,
            ),
            versions=versions,
            requirement_extraction=extraction,
            semantic=semantic,
            lexical=lexical,
            presentation_quality=presentation,
            pdf_recovery=pdf_recovery,
            ats_guidance=ats_guidance,
            semantic_shadow=shadow,
        )
        if scanner2_mode == "shadow" and not scanner2_extraction:
            result = result.model_copy(update={
                "scanner2_shadow": self._scanner2_shadow(job_description, cv),
            })
        return result


__all__ = [
    "LEXICAL_VERSION",
    "MATCHER_VERSION",
    "PDF_RENDERER_VERSION",
    "ATS_GUIDANCE_VERSION",
    "ScannerService",
    "canonicalize_scanner_cv",
    "fingerprint_scan_inputs",
    "scanner_versions_for_extraction",
]
