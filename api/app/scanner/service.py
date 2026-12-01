"""Composition root for the independent scanner analyses."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.scanner.ats_guidance import ATS_GUIDANCE_VERSION, analyze_ats_guidance
from app.scanner.lexical import analyze_lexical_visibility
from app.scanner.pdf_recovery import PDF_ANALYSIS_VERSION, analyze_pdf_recovery
from app.scanner.quality import QUALITY_VERSION, analyze_presentation_quality
from app.scanner.requirements import RequirementExtraction
from app.scanner.results import (
    AnalysisStatus,
    ScanInputFingerprints,
    ScanResult,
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

if TYPE_CHECKING:
    from app.config import Settings
    from app.scanner.engine.pipeline import Scanner2Pipeline

logger = logging.getLogger(__name__)

LEXICAL_VERSION = "ats-lexical-v7"
SCANNER2_EXTRACTOR_PREFIX = "scanner2-extractor"
# Bump when renderer code changes in a way that can alter PDF output while
# the canonical CV payload and template manifest remain unchanged.
PDF_RENDERER_VERSION = "aergia-pdf-render-v10"


def _scanner2_extractor_version(settings: Settings) -> str:
    """Return the scanner2 extractor identity for the configured artifacts."""

    from app.scanner.engine.runtime import artifact_digest

    return (
        f"{SCANNER2_EXTRACTOR_PREFIX}-v1@"
        f"{artifact_digest(settings.scanner2_classifier_dir) or 'unknown00'}"
    )


def _scanner2_matcher_version(settings: Settings) -> str:
    """Return the scanner2 runtime identity for the configured artifacts."""

    from app.scanner.engine.runtime import scanner2_runtime_version

    return scanner2_runtime_version(settings)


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

    from app.config import get_settings

    return ScannerVersions(
        extractor_version=extraction.extractor_version,
        matcher_version=_scanner2_matcher_version(get_settings()),
        lexical_version=LEXICAL_VERSION,
        quality_version=QUALITY_VERSION,
        pdf_analysis_version=PDF_ANALYSIS_VERSION,
        semantic_score_version=SEMANTIC_SCORE_VERSION,
        lexical_score_version=LEXICAL_SCORE_VERSION,
        pdf_score_version=PDF_SCORE_VERSION,
        classification_warning_version=CLASSIFICATION_WARNING_VERSION,
        ats_guidance_version=ATS_GUIDANCE_VERSION,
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
        *,
        scanner2_factory: Callable[[], Scanner2Pipeline] | None = None,
    ) -> None:
        self._scanner2_factory = scanner2_factory
        self._scanner2_pipeline_instance: Scanner2Pipeline | None = None
        self._scanner2_pipeline_resolved = False

    def _scanner2_settings(self) -> Settings:
        from app.config import get_settings

        return get_settings()

    def _scanner2_pipeline(self) -> Scanner2Pipeline:
        """Resolve the scanner2 pipeline lazily so construction stays cheap."""

        if not self._scanner2_pipeline_resolved:
            self._scanner2_pipeline_resolved = True
            if self._scanner2_factory is not None:
                self._scanner2_pipeline_instance = self._scanner2_factory()
            else:
                from app.scanner.engine.runtime import build_scanner2_pipeline

                self._scanner2_pipeline_instance = build_scanner2_pipeline(
                    self._scanner2_settings()
                )
        assert self._scanner2_pipeline_instance is not None
        return self._scanner2_pipeline_instance

    def _scanner2_extraction(self, job_description: str) -> RequirementExtraction:
        """Extract requirements with the scanner2 classifier and shared error handling."""

        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        pipeline = self._scanner2_pipeline()
        from app.scanner.engine.extractor import Scanner2Extractor

        extractor_version = pipeline.extractor_version or _scanner2_extractor_version(
            self._scanner2_settings()
        )

        # Reuse the pipeline's assembled classifier and resolved version.
        extractor = Scanner2Extractor(
            pipeline.classifier, extractor_version=extractor_version
        )
        try:
            return extractor.extract(job_description)
        except (RuntimeError, ValidationError) as error:
            logger.exception("scanner2 extraction failed")
            return RequirementExtraction(
                status="failed",
                source_hash=_sha256(job_description.encode("utf-8")),
                extractor_version=extractor_version,
                warnings=[f"requirement_extraction_failed:{type(error).__name__}"],
            )

    def _scanner2_semantic(self, extraction: RequirementExtraction, cv: object) -> SemanticAnalysis:
        """Match a frozen extraction through the pipeline's matcher path."""

        pipeline = self._scanner2_pipeline()
        from app.scanner.engine.matcher import Scanner2Matcher

        # Compose the same matcher pipeline.scan builds, so a frozen scanner2
        # extraction follows the identical retrieval/adjudication path.
        matcher = Scanner2Matcher(
            pipeline.retriever,
            pipeline.adjudicator,
            top_k=pipeline.top_k,
            constraint_evaluator=pipeline.constraint_evaluator,
        )
        return matcher.evaluate(extraction.requirements, cv)

    def extract_requirements(self, job_description: str) -> RequirementExtraction:
        """Extract one versioned requirement interpretation for a job."""

        if not job_description or not job_description.strip():
            raise ValueError("job_description must not be blank")
        return self._scanner2_extraction(job_description)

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

        extraction = self.extract_requirements(job_description)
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

        if extraction.status == "failed":
            semantic = SemanticAnalysis(
                status=AnalysisStatus.FAILED, uncertainty_reason="processing_failed",
                uncertainty_detail="The job requirements could not be processed. Rescan to try again.",
            )
        else:
            semantic = self._scanner2_semantic(extraction, cv)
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
        versions = scanner_versions_for_extraction(extraction)
        return ScanResult(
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
        )


__all__ = [
    "LEXICAL_VERSION",
    "PDF_RENDERER_VERSION",
    "ATS_GUIDANCE_VERSION",
    "ScannerService",
    "canonicalize_scanner_cv",
    "fingerprint_scan_inputs",
    "scanner_versions_for_extraction",
]
