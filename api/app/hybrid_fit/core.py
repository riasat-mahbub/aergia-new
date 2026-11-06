"""Pure contracts and scoring core for optional manual hybrid job fit.

The scanner remains unchanged. This module freezes its preliminary inventory,
lets an agent reconcile that inventory, validates source and CV citations, and
projects manual leaf assessments through the existing deterministic score.
It does not claim that citation validation proves entailment.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from copy import deepcopy
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.scanner.aggregation import evaluate_requirement
from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage, flatten_cv_text
from app.scanner.requirements import (
    AllExpression,
    AnyExpression,
    CandidateFacingKind,
    ExamplesExpression,
    ExpressionNode,
    Requirement,
    RequirementExtraction,
    RequirementLeaf,
)
from app.scanner.results import (
    AnalysisStatus,
    CVLocation,
    ConstraintEvidence,
    Evidence,
    EvidenceMethod,
    EvidenceStatus,
    EvidenceStrength,
    ExpressionEvaluation,
    RequirementEvaluation,
    SemanticAnalysis,
    ScoreStatus,
)
from app.scanner.scoring import SEMANTIC_SCORE_VERSION, score_semantic_analysis
from app.scanner.service import MATCHER_VERSION, canonicalize_scanner_cv


HYBRID_FIT_VERSION = "hybrid-fit-v1"
_POLICY_VERSION = "hybrid-fit-policy-v1"
_RULE_ONLY_EXTRACTOR_VERSION = "rule-only-manual-baseline"
_MAX_REPORT_REQUIREMENTS = 100
_HARD_CONSTRAINT_KINDS = frozenset(
    {
        "minimum_years",
        "experience_duration",
        "degree",
        "certification",
        "language_proficiency",
        "work_authorization",
        "geographic_eligibility",
        "numeric_threshold",
    }
)


class HybridFitError(ValueError):
    """A submitted manual report does not satisfy the frozen snapshot."""

    def __init__(
        self,
        _detail: str = "",
        *,
        code: str = "invalid_report",
        diagnostics: list[dict[str, object]] | None = None,
    ) -> None:
        # Do not echo job text, CV excerpts, or arbitrary agent output from
        # validation failures. Routes can safely return these fixed metadata.
        super().__init__("Hybrid report failed validation.")
        if code == "invalid_report":
            detail = _detail.casefold()
            classifications = (
                (("citation path", "citation_path_invalid"), ("citation excerpt", "citation_excerpt_mismatch"),
                 ("citation", "citation_identity_mismatch")),
                (("source", "job_source_mismatch"),),
                (("constraint", "constraint_changed"), ("hard constraint", "constraint_changed")),
                (("optional", "optional_structure_changed"),),
                (("disposition", "baseline_disposition_invalid"),),
                (("review", "inventory_incomplete"), ("inventory", "inventory_incomplete")),
                (("weight", "weight_invalid"),),
            )
            for group in classifications:
                matched = next((mapped for phrase, mapped in group if phrase in detail), None)
                if matched:
                    code = matched
                    break
        self.code = code[:80]
        safe: list[dict[str, object]] = []
        for item in (diagnostics or [])[:20]:
            if not isinstance(item, Mapping):
                continue
            loc = item.get("loc", [])
            error_type = item.get("type", "hybrid_fit_error")
            safe.append(
                {
                    "code": self.code,
                    "loc": [str(part)[:80] for part in loc[:8]] if isinstance(loc, list) else [],
                    "type": str(error_type)[:100],
                }
            )
        self.diagnostics = safe or [{"code": self.code, "loc": [], "type": "hybrid_fit_error"}]


HybridFitValidationError = HybridFitError


class HybridModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BaselineDisposition(HybridModel):
    baseline_requirement_id: str = Field(min_length=1, max_length=128)
    disposition: Literal["retained", "replaced", "excluded"]
    reason: str = Field(min_length=1, max_length=2_000)
    replacement_id: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def replacement_id_matches_disposition(self) -> BaselineDisposition:
        if (self.disposition == "replaced") != (self.replacement_id is not None):
            raise ValueError("replacement_id is required only for a replaced baseline requirement")
        if self.disposition == "retained" and self.replacement_id is not None:
            raise ValueError("retained requirements cannot have replacement_id")
        return self


class AddedRequirement(HybridModel):
    requirement_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=2_000)


class LeafAssessment(HybridModel):
    leaf_id: str = Field(min_length=1, max_length=128)
    status: EvidenceStatus
    reason: str = Field(min_length=1, max_length=2_000)
    citations: list[CVLocation] = Field(default_factory=list, max_length=50)


class HybridReport(HybridModel):
    """Closed, context-bound complete reconciliation and manual assessment."""

    version: Literal["hybrid-fit-v1"]
    context_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    inventory_complete: bool
    requirements: list[Requirement] = Field(max_length=_MAX_REPORT_REQUIREMENTS)
    baseline_dispositions: list[BaselineDisposition] = Field(max_length=100)
    additions: list[AddedRequirement] = Field(default_factory=list, max_length=100)
    assessments: list[LeafAssessment] = Field(max_length=1_000)
    reviewed_requirement_ids: list[str] = Field(default_factory=list, max_length=200)


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256(value: object) -> str:
    raw = value if isinstance(value, bytes) else _canonical_json(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalized_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _plain(value: object) -> object:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")  # type: ignore[union-attr]
    return value


def _extract_from_preliminary(preliminary: object) -> RequirementExtraction | None:
    candidate = preliminary
    if hasattr(candidate, "requirement_extraction"):
        candidate = getattr(candidate, "requirement_extraction")
    elif isinstance(candidate, Mapping):
        if isinstance(candidate.get("requirement_extraction"), (Mapping, RequirementExtraction)):
            candidate = candidate["requirement_extraction"]
        elif isinstance(candidate.get("canonical_result"), Mapping):
            result = candidate["canonical_result"]
            candidate = result.get("requirement_extraction", result.get("requirements"))
    if candidate is None:
        return None
    try:
        return RequirementExtraction.model_validate(_plain(candidate))
    except (ValidationError, TypeError, ValueError):
        return None


def _rule_only_extraction(job_description: str) -> RequirementExtraction:
    extraction = extract_requirements_from_entities(job_description, {"entities": {}})
    return extraction.model_copy(update={"extractor_version": _RULE_ONLY_EXTRACTOR_VERSION})


def _cv_object(cv: object | None) -> object:
    if cv is None:
        return {"sections": []}
    return cv


def _field_base_identity(field: object) -> tuple[str, str, str, str]:
    return (
        str(getattr(field, "section_id", None) or ""),
        str(getattr(field, "section_type", "")),
        str(getattr(field, "entry_id", None) or ""),
        str(getattr(field, "field_key", "")),
    )


def _cv_fields(cv: object | None) -> list[dict[str, object]]:
    source_fields = flatten_cv_text(_cv_object(cv))
    counts = Counter(_field_base_identity(field) for field in source_fields)
    occurrences: defaultdict[tuple[str, str, str, str], int] = defaultdict(int)
    result: list[dict[str, object]] = []
    for field in source_fields:
        identity = _field_base_identity(field)
        occurrence = occurrences[identity]
        occurrences[identity] += 1
        stable_identity: tuple[object, ...] = identity
        if counts[identity] > 1:
            stable_identity = (*identity, occurrence)
        location = CVLocation(
            section_id=field.section_id,
            section_type=field.section_type,
            entry_id=field.entry_id,
            field_path=field.field_path,
            excerpt=field.text,
        )
        result.append(
            {
                "field_id": _sha256(stable_identity),
                "identity": list(stable_identity),
                "identity_is_unique": counts[identity] == 1,
                "location": location.model_dump(mode="json"),
                "text": field.text,
            }
        )
    return result


def _cv_semantic_hash(fields: Sequence[Mapping[str, object]]) -> str:
    # Text fields, stable section/entry IDs and field keys are semantic input.
    # Array order, typography, colors, layout and template settings are not.
    signature = sorted(
        (
            _canonical_json(item.get("identity")),
            str(item.get("text", "")),
        )
        for item in fields
    )
    return _sha256(signature)


def _policy() -> dict[str, str]:
    return {
        "hybrid_fit": HYBRID_FIT_VERSION,
        "hybrid_policy": _POLICY_VERSION,
        "scanner_matcher": MATCHER_VERSION,
        "scanner_semantic_score": SEMANTIC_SCORE_VERSION,
    }


def _context_hash(
    *,
    job_hash: str,
    cv_hash: str,
    extraction_hash: str,
    preliminary_hash: str,
    policy_hash: str,
    as_of: str,
) -> str:
    return _sha256(
        {
            "job_description_sha256": job_hash,
            "cv_semantic_sha256": cv_hash,
            "requirement_extraction_sha256": extraction_hash,
            "preliminary_findings_sha256": preliminary_hash,
            "policy_sha256": policy_hash,
            "as_of": as_of,
        }
    )


def _field_map(fields: Sequence[Mapping[str, object]]) -> dict[str, Mapping[str, object]]:
    return {str(item["field_id"]): item for item in fields}


def _previous_parts(previous: dict | None) -> tuple[dict | None, dict | None]:
    if not isinstance(previous, dict):
        return None, None
    if isinstance(previous.get("context"), dict):
        previous_context = previous["context"]
    elif "fields" in previous and "context_hash" in previous:
        previous_context = previous
    elif isinstance(previous.get("snapshot"), dict):
        previous_context = previous["snapshot"]
    else:
        previous_context = None

    previous_report: dict | None = None
    for source in (
        previous.get("report"),
        previous.get("canonical_report"),
        (previous.get("canonical_result") or {}).get("report")
        if isinstance(previous.get("canonical_result"), Mapping)
        else None,
        previous_context.get("prior_report") if previous_context else None,
    ):
        if isinstance(source, Mapping):
            previous_report = dict(source)
            break
    return previous_context, previous_report


def _requirement_ids(requirements: Sequence[object]) -> list[str]:
    result: list[str] = []
    for item in requirements:
        data = _plain(item)
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            result.append(data["id"])
    return result


def _preliminary_artifact(
    preliminary: object | None,
    *,
    job_hash: str,
    cv: object | None,
) -> tuple[dict[str, object] | None, dict[str, object] | None, bool | None]:
    raw = _plain(preliminary)
    if isinstance(raw, Mapping) and isinstance(raw.get("scanner_result"), Mapping):
        raw = raw["scanner_result"]
    if not isinstance(raw, Mapping):
        return None, None, None
    if isinstance(raw.get("canonical_result"), Mapping):
        nested = raw["canonical_result"]
        if isinstance(nested.get("preliminary_report"), Mapping):
            raw = nested["preliminary_report"]
    if "requirement_extraction" not in raw and "semantic" not in raw:
        return None, None, None

    keep = (
        "schema_version",
        "created_at",
        "input_fingerprints",
        "versions",
        "requirement_extraction",
        "semantic",
    )
    artifact = {key: raw[key] for key in keep if key in raw}
    extraction = raw.get("requirement_extraction")
    semantic = raw.get("semantic")
    summary: dict[str, object] = {}
    if isinstance(extraction, Mapping):
        summary["requirement_extraction_status"] = extraction.get("status")
        summary["requirement_count"] = len(extraction.get("requirements", [])) if isinstance(extraction.get("requirements"), list) else 0
        summary["extraction_warnings"] = extraction.get("warnings", [])
    if isinstance(semantic, Mapping):
        summary["semantic_status"] = semantic.get("status")
        summary["semantic_summary"] = semantic.get("summary")
        summary["uncertainty_reason"] = semantic.get("uncertainty_reason")
        summary["uncertainty_detail"] = semantic.get("uncertainty_detail")
        evaluations = semantic.get("requirements", [])
        summary["requirement_findings"] = [
            {
                "requirement_id": item.get("requirement_id"),
                "status": item.get("status"),
                "uncertainty_reason": item.get("uncertainty_reason"),
                "uncertainty_detail": item.get("uncertainty_detail"),
            }
            for item in evaluations
            if isinstance(item, Mapping)
        ] if isinstance(evaluations, list) else []

    fingerprints = raw.get("input_fingerprints")
    if not isinstance(fingerprints, Mapping):
        return artifact, summary, None
    current_cv_hash = hashlib.sha256(
        _canonical_json(canonicalize_scanner_cv(_cv_object(cv))).encode("utf-8")
    ).hexdigest()
    current = (
        fingerprints.get("job_description_sha256") == job_hash
        and fingerprints.get("cv_content_sha256") == current_cv_hash
    )
    return artifact, summary, current


def _preliminary_findings_hash(artifact: Mapping[str, object] | None) -> str:
    if artifact is None:
        return _sha256(None)
    semantic = deepcopy(artifact.get("semantic"))
    if isinstance(semantic, dict):
        evidence_rows = semantic.get("evidence", [])
        if isinstance(evidence_rows, list):
            for evidence in evidence_rows:
                if not isinstance(evidence, dict):
                    continue
                locations = evidence.get("locations", [])
                if isinstance(locations, list):
                    for location in locations:
                        if isinstance(location, dict):
                            # Paths are positions, not semantics. They are
                            # remapped from stable CV field identities.
                            location.pop("field_path", None)
    return _sha256(
        {
            "versions": artifact.get("versions"),
            "requirement_extraction": artifact.get("requirement_extraction"),
            "semantic": semantic,
        }
    )


def _walk_expression(node: ExpressionNode) -> list[ExpressionNode]:
    result = [node]
    if isinstance(node, ExamplesExpression):
        result.extend(_walk_expression(node.subject))
        for child in node.examples:
            result.extend(_walk_expression(child))
    elif isinstance(node, (AllExpression, AnyExpression)):
        for child in node.children:
            result.extend(_walk_expression(child))
    return result


def _leaf_nodes(requirements: Sequence[Requirement]) -> list[RequirementLeaf]:
    return [
        node
        for requirement in requirements
        for node in _walk_expression(requirement.expression)
        if isinstance(node, RequirementLeaf)
    ]


def _leaf_ids(requirements: Sequence[Requirement]) -> list[str]:
    return [item.id for item in _leaf_nodes(requirements)]


def _baseline_template(extraction: RequirementExtraction, context_hash: str) -> dict[str, object]:
    return {
        "version": HYBRID_FIT_VERSION,
        "context_hash": context_hash,
        "inventory_complete": False,
        "requirements": [item.model_dump(mode="json") for item in extraction.requirements],
        "baseline_dispositions": [
            {
                "baseline_requirement_id": requirement.id,
                "disposition": "retained",
                "reason": "Retain the preliminary item only after reviewing it against the full job description.",
            }
            for requirement in extraction.requirements
        ],
        "additions": [],
        "assessments": [],
        "reviewed_requirement_ids": [],
    }


def _path_remap(
    previous_fields: Sequence[Mapping[str, object]],
    current_fields: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    previous_by_id = _field_map(previous_fields)
    current_by_id = _field_map(current_fields)
    result: dict[str, dict[str, object]] = {}
    for field_id, old in previous_by_id.items():
        new = current_by_id.get(field_id)
        if not new or old.get("text") != new.get("text"):
            continue
        if not old.get("identity_is_unique") or not new.get("identity_is_unique"):
            continue
        old_path = str((old.get("location") or {}).get("field_path", ""))
        new_location = dict(new.get("location") or {})
        new_path = str(new_location.get("field_path", ""))
        if old_path and new_path and old_path != new_path:
            result[old_path] = new_location
    return result


def _delta(
    previous_context: dict | None,
    previous_report: dict | None,
    *,
    fields: list[dict[str, object]],
    job_hash: str,
    cv_hash: str,
    extraction_hash: str,
    preliminary_hash: str,
    policy_hash: str,
    as_of: str,
    baseline_ids: Sequence[str],
) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    if previous_context is None:
        current_ids = set(baseline_ids)
        report_ids = set(_requirement_ids(previous_report.get("requirements", []))) if previous_report else set()
        return (
            {
                "kind": "initial",
                "initial": True,
                "job_changed": False,
                "cv_text_changed": False,
                "policy_changed": False,
                "as_of_changed": False,
                "baseline_changed": False,
                "preliminary_findings_changed": False,
                "added_fields": fields,
                "removed_fields": [],
                "changed_fields": [],
                "reordered_fields": [],
                "requires_assessment_review": True,
                "affected_requirement_ids": sorted(current_ids | report_ids),
            },
            {},
        )

    previous_fields = previous_context.get("fields", [])
    if not isinstance(previous_fields, list):
        previous_fields = []
    old_by_id = _field_map(previous_fields)
    current_by_id = _field_map(fields)
    added = [current_by_id[key] for key in sorted(current_by_id.keys() - old_by_id.keys())]
    removed = [old_by_id[key] for key in sorted(old_by_id.keys() - current_by_id.keys())]
    changed: list[dict[str, object]] = []
    reordered: list[dict[str, object]] = []
    for field_id in sorted(current_by_id.keys() & old_by_id.keys()):
        old = old_by_id[field_id]
        current = current_by_id[field_id]
        if old.get("text") != current.get("text"):
            changed.append({"field_id": field_id, "before": old, "after": current})
        elif (old.get("location") or {}).get("field_path") != (current.get("location") or {}).get("field_path"):
            reordered.append(
                {
                    "field_id": field_id,
                    "before_path": (old.get("location") or {}).get("field_path"),
                    "after_path": (current.get("location") or {}).get("field_path"),
                }
            )

    old_job_hash = previous_context.get("job_description_sha256")
    old_cv_hash = previous_context.get("cv_semantic_sha256")
    old_extraction_hash = previous_context.get("requirement_extraction_sha256")
    old_preliminary_hash = previous_context.get("preliminary_findings_sha256")
    old_policy_hash = previous_context.get("policy_sha256")
    old_as_of = previous_context.get("as_of")
    job_changed = old_job_hash != job_hash
    cv_text_changed = old_cv_hash != cv_hash
    extraction_changed = old_extraction_hash != extraction_hash
    preliminary_changed = old_preliminary_hash != preliminary_hash
    policy_changed = old_policy_hash != policy_hash
    as_of_changed = old_as_of != as_of
    baseline_changed = extraction_changed
    semantic_change = any(
        (job_changed, cv_text_changed, policy_changed, as_of_changed, extraction_changed, preliminary_changed)
    )
    old_baseline_ids = set(_requirement_ids(previous_context.get("requirements", [])))
    prior_report_ids = set(_requirement_ids(previous_report.get("requirements", []))) if previous_report else set()
    affected = sorted(
        (old_baseline_ids | prior_report_ids | set(baseline_ids)) if semantic_change else set()
    )
    kind = "unchanged"
    if job_changed:
        kind = "job_description_changed"
    elif cv_text_changed:
        kind = "cv_text_changed"
    elif policy_changed:
        kind = "policy_changed"
    elif as_of_changed:
        kind = "as_of_changed"
    elif extraction_changed:
        kind = "baseline_changed"
    elif preliminary_changed:
        kind = "preliminary_findings_changed"
    elif reordered:
        kind = "paths_remapped"

    delta = {
        "kind": kind,
        "initial": False,
        "job_changed": job_changed,
        "cv_text_changed": cv_text_changed,
        "policy_changed": policy_changed,
        "as_of_changed": as_of_changed,
        "baseline_changed": baseline_changed,
        "preliminary_findings_changed": preliminary_changed,
        "added_fields": added,
        "removed_fields": removed,
        "changed_fields": changed,
        "reordered_fields": reordered,
        "requires_assessment_review": semantic_change,
        "affected_requirement_ids": affected,
    }
    return delta, _path_remap(previous_fields, fields)


def _remap_location(location: dict, path_remap: Mapping[str, Mapping[str, object]]) -> dict:
    old_path = location.get("field_path")
    current = path_remap.get(str(old_path))
    if current is None:
        return location
    remapped = dict(current)
    remapped["excerpt"] = location.get("excerpt")
    return remapped


def _template_from_previous(
    previous_report: dict | None,
    *,
    context_hash: str,
    path_remap: Mapping[str, Mapping[str, object]],
    delta: Mapping[str, object],
    baseline: RequirementExtraction,
) -> dict[str, object]:
    if not previous_report or delta.get("job_changed") or delta.get("baseline_changed"):
        return _baseline_template(baseline, context_hash)
    report = deepcopy(previous_report)
    report["version"] = HYBRID_FIT_VERSION
    report["context_hash"] = context_hash
    # A fresh snapshot only carries the previous attestations as a proposed
    # template. Any semantic input change requires a new explicit review.
    if delta.get("requires_assessment_review"):
        report["reviewed_requirement_ids"] = []
    requirements = report.get("requirements", [])
    if not isinstance(requirements, list):
        return _baseline_template(baseline, context_hash)
    assessments = report.get("assessments", [])
    if isinstance(assessments, list):
        for assessment in assessments:
            if not isinstance(assessment, dict):
                continue
            citations = assessment.get("citations", [])
            if isinstance(citations, list):
                assessment["citations"] = [
                    _remap_location(dict(citation), path_remap)
                    for citation in citations
                    if isinstance(citation, Mapping)
                ]
    return report


def snapshot_context(
    job_description: str,
    cv: object | None,
    preliminary: object | None,
    previous: dict | None = None,
    as_of: date | None = None,
) -> dict[str, object]:
    """Freeze raw JD, CV text fields, baseline inventory and reuse delta.

    ``cv`` accepts an ORM CV, persisted wire ``sections`` or a typed Document.
    ``previous`` accepts a prior snapshot or ``{"context": snapshot,
    "report": canonical_report}`` so the delta can compare semantic text and
    remap citation paths after a section or entry reorder.
    """

    if not isinstance(job_description, str) or not job_description.strip():
        raise ValueError("job_description must not be blank")

    current_date = as_of or date.today()
    rule_extraction = _rule_only_extraction(job_description)
    extracted = _extract_from_preliminary(preliminary)
    baseline_origin = "scanner"
    warning: str | None = None
    if extracted is None:
        extracted = rule_extraction
        baseline_origin = "rule_only"
        warning = "No usable scanner inventory was supplied; the rule-only inventory needs full-job review."
    elif extracted.source_hash != hashlib.sha256(job_description.encode("utf-8")).hexdigest():
        extracted = rule_extraction
        baseline_origin = "rule_only_after_stale_extraction"
        warning = "The supplied preliminary inventory was bound to different job text; rule-only extraction was used."
    elif extracted.status == "failed" and not extracted.requirements:
        extracted = rule_extraction
        baseline_origin = "rule_only_after_failed_extraction"
        warning = "The preliminary extraction failed; rule-only extraction was used for repair."

    fields = _cv_fields(cv)
    cv_snapshot = canonicalize_scanner_cv(_cv_object(cv))
    job_hash = hashlib.sha256(job_description.encode("utf-8")).hexdigest()
    cv_hash = _cv_semantic_hash(fields)
    extraction_dump = extracted.model_dump(mode="json")
    extraction_hash = _sha256(extraction_dump)
    preliminary_report, preliminary_summary, preliminary_current = _preliminary_artifact(
        preliminary,
        job_hash=job_hash,
        cv=cv,
    )
    preliminary_hash = _preliminary_findings_hash(preliminary_report)
    policy = _policy()
    policy_hash = _sha256(policy)
    as_of_text = current_date.isoformat()
    frozen_context_hash = _context_hash(
        job_hash=job_hash,
        cv_hash=cv_hash,
        extraction_hash=extraction_hash,
        preliminary_hash=preliminary_hash,
        policy_hash=policy_hash,
        as_of=as_of_text,
    )

    previous_context, previous_report = _previous_parts(previous)
    delta, path_remap = _delta(
        previous_context,
        previous_report,
        fields=fields,
        job_hash=job_hash,
        cv_hash=cv_hash,
        extraction_hash=extraction_hash,
        preliminary_hash=preliminary_hash,
        policy_hash=policy_hash,
        as_of=as_of_text,
        baseline_ids=[item.id for item in extracted.requirements],
    )
    report_template = _template_from_previous(
        previous_report,
        context_hash=frozen_context_hash,
        path_remap=path_remap,
        delta=delta,
        baseline=extracted,
    )
    if not previous_report or delta.get("requires_assessment_review"):
        # Keep the template convenient to fill while making review an explicit
        # top-level action. The report must echo every ID after reviewing it.
        report_template["reviewed_requirement_ids"] = []

    diagnostics: list[str] = []
    if warning:
        diagnostics.append(warning)
    if cv is None:
        diagnostics.append("No CV is linked. Citations and a numeric fit score are unavailable.")
    if extracted.status != "evaluated":
        diagnostics.append(f"Preliminary inventory status is {extracted.status}; complete review is required.")
    if preliminary_current is False:
        diagnostics.append("The supplied scanner findings used different job or CV input and are advisory only.")

    context: dict[str, object] = {
        "version": HYBRID_FIT_VERSION,
        "context_hash": frozen_context_hash,
        "job_description": job_description,
        "job_description_sha256": job_hash,
        "cv_missing": cv is None,
        "cv_snapshot": cv_snapshot,
        "fields": fields,
        "cv_semantic_sha256": cv_hash,
        "requirement_extraction_sha256": extraction_hash,
        "preliminary_findings_sha256": preliminary_hash,
        "preliminary_findings_current": preliminary_current,
        "preliminary_report": preliminary_report,
        "preliminary_findings_summary": preliminary_summary,
        "policy": policy,
        "policy_sha256": policy_hash,
        "as_of": as_of_text,
        "baseline_origin": baseline_origin,
        "baseline": extraction_dump,
        "baseline_status": extracted.status,
        "requirements": [item.model_dump(mode="json") for item in extracted.requirements],
        "rule_only_inventory": rule_extraction.model_dump(mode="json"),
        "rule_only_inventory_sha256": _sha256(rule_extraction.model_dump(mode="json")),
        "path_remap": path_remap,
        "delta": delta,
        "template": report_template,
        "submission_schema": HybridReport.model_json_schema(),
        "diagnostics": diagnostics,
    }
    return context


def context_is_current(
    context: dict,
    job_description: str,
    cv: object | None,
    as_of: date | None = None,
) -> bool:
    """Return whether semantic inputs and the current policy match a snapshot."""

    if not isinstance(context, Mapping):
        return False
    if not isinstance(job_description, str) or not job_description.strip():
        return False
    current_date = (as_of or date.today()).isoformat()
    job_hash = hashlib.sha256(job_description.encode("utf-8")).hexdigest()
    cv_hash = _cv_semantic_hash(_cv_fields(cv))
    policy_hash = _sha256(_policy())
    expected = _context_hash(
        job_hash=job_hash,
        cv_hash=cv_hash,
        extraction_hash=str(context.get("requirement_extraction_sha256", "")),
        preliminary_hash=str(context.get("preliminary_findings_sha256", "")),
        policy_hash=policy_hash,
        as_of=current_date,
    )
    return (
        context.get("context_hash") == expected
        and context.get("job_description_sha256") == job_hash
        and context.get("cv_semantic_sha256") == cv_hash
        and context.get("policy_sha256") == policy_hash
        and context.get("as_of") == current_date
    )


def _requirement_source_check(requirement: Requirement, job_description: str) -> None:
    source = requirement.source
    if source.source_end > len(job_description) or source.source_start >= source.source_end:
        raise HybridFitError(f"Requirement {requirement.id} has an out-of-range job citation.")
    if job_description[source.source_start : source.source_end] != source.original_text:
        raise HybridFitError(f"Requirement {requirement.id} source text must exactly match its job range.")
    section = source.section
    if section and section.source_start is not None:
        if section.source_end is None or section.source_end > len(job_description):
            raise HybridFitError(f"Requirement {requirement.id} section range exceeds the job description.")
    for node in _walk_expression(requirement.expression):
        if not isinstance(node, RequirementLeaf):
            continue
        if (node.source_start is None) != (node.source_end is None):
            raise HybridFitError(f"Leaf {node.id} must provide both source range endpoints.")
        if node.source_start is not None:
            if node.source_end is None or node.source_end > len(job_description):
                raise HybridFitError(f"Leaf {node.id} has an out-of-range job citation.")
            if node.source_start < source.source_start or node.source_end > source.source_end:
                raise HybridFitError(f"Leaf {node.id} source range must stay within its requirement range.")
        for constraint in node.constraints:
            if constraint.source_text not in source.original_text:
                raise HybridFitError(
                    f"Constraint {constraint.id} source text must be quoted by requirement {requirement.id}."
                )


def _constraint_signature(constraint: object) -> str:
    data = dict(_plain(constraint) or {})
    for key in ("id", "source_text", "confidence"):
        data.pop(key, None)
    return _canonical_json(data)


def _constraint_inventory(requirement: Requirement, *, hard_only: bool = False) -> set[str]:
    result = set()
    for leaf in _leaf_nodes([requirement]):
        for constraint in leaf.constraints:
            if hard_only and constraint.kind not in _HARD_CONSTRAINT_KINDS:
                continue
            result.add(_constraint_signature(constraint))
    return result


def _source_overlaps(left: Requirement, right: Requirement) -> bool:
    return left.source.source_start < right.source.source_end and right.source.source_start < left.source.source_end


def _rule_requirements(context: Mapping[str, object]) -> list[Requirement]:
    try:
        extraction = RequirementExtraction.model_validate(context.get("rule_only_inventory"))
    except (ValidationError, TypeError, ValueError) as exc:
        raise HybridFitError("Frozen rule-only constraint inventory is invalid.") from exc
    return extraction.requirements


def _baseline_requirements(context: Mapping[str, object]) -> list[Requirement]:
    try:
        extraction = RequirementExtraction.model_validate(context.get("baseline"))
    except (ValidationError, TypeError, ValueError) as exc:
        raise HybridFitError("Frozen preliminary inventory is invalid.") from exc
    return extraction.requirements


def _validate_unique_requirement_tree(requirements: Sequence[Requirement]) -> None:
    req_ids = [item.id for item in requirements]
    if len(req_ids) != len(set(req_ids)):
        raise HybridFitError("Reconciled requirement IDs must be unique.")
    node_ids: list[str] = []
    for requirement in requirements:
        for node in _walk_expression(requirement.expression):
            node_ids.append(node.id)
            if isinstance(node, RequirementLeaf):
                leaf_constraints = [constraint.id for constraint in node.constraints]
                if len(leaf_constraints) != len(set(leaf_constraints)):
                    raise HybridFitError(f"Constraint IDs must be unique within leaf {node.id}.")
        if not 0 < requirement.weight <= 1:
            raise HybridFitError(f"Requirement {requirement.id} weight must be greater than zero and at most one.")
    if len(node_ids) != len(set(node_ids)):
        raise HybridFitError("Requirement expression node IDs must be unique across the report.")


def _canonical_weight(requirement: Requirement) -> float:
    """Server-owned weight policy shared with the scanner extractor."""

    return 0.5 if requirement.classification is CandidateFacingKind.CANDIDATE_EXPECTATION else 1.0


def _optional_count(requirement: Requirement) -> int:
    return sum(node.modifiers.optional for node in _walk_expression(requirement.expression))


def _validate_reconciliation(
    context: Mapping[str, object],
    report: HybridReport,
) -> tuple[list[Requirement], dict[str, str]]:
    job_description = str(context["job_description"])
    baseline = _baseline_requirements(context)
    baseline_by_id = {item.id: item for item in baseline}
    reported_by_id = {item.id: item for item in report.requirements}
    _validate_unique_requirement_tree(report.requirements)

    dispositions = report.baseline_dispositions
    disposition_by_id = {item.baseline_requirement_id: item for item in dispositions}
    if len(disposition_by_id) != len(dispositions):
        raise HybridFitError("Each baseline requirement may have only one disposition.")
    if set(disposition_by_id) != set(baseline_by_id):
        raise HybridFitError("Every baseline requirement must be retained, replaced, or excluded exactly once.")

    replacement_for_report: dict[str, str] = {}
    accounted_report_ids: set[str] = set()
    for baseline_id, disposition in disposition_by_id.items():
        original = baseline_by_id[baseline_id]
        if disposition.disposition == "excluded":
            if _constraint_inventory(original, hard_only=True):
                raise HybridFitError(
                    f"Requirement {baseline_id} contains a deterministic hard constraint and cannot be excluded."
                )
            continue
        report_id = baseline_id if disposition.disposition == "retained" else str(disposition.replacement_id)
        current = reported_by_id.get(report_id)
        if current is None:
            raise HybridFitError(f"Disposition for {baseline_id} refers to missing requirement {report_id}.")
        if report_id in accounted_report_ids:
            raise HybridFitError("A reconciled requirement cannot satisfy multiple baseline dispositions.")
        accounted_report_ids.add(report_id)
        replacement_for_report[report_id] = baseline_id
        if disposition.disposition == "retained":
            if current.model_dump(mode="json") != original.model_dump(mode="json"):
                raise HybridFitError(
                    f"Retained requirement {baseline_id} must be identical to the frozen baseline; use replaced for corrections."
                )
        else:
            if not _source_overlaps(original, current):
                raise HybridFitError(f"Replacement {report_id} must cite the source range of its baseline item.")
            if current.expression.modifiers.optional != original.expression.modifiers.optional:
                raise HybridFitError(f"Replacement {report_id} cannot change the baseline root optionality.")
            if _optional_count(current) > _optional_count(original):
                raise HybridFitError(f"Replacement {report_id} cannot introduce optional obligations.")

    additions_by_id = {item.requirement_id: item for item in report.additions}
    if len(additions_by_id) != len(report.additions):
        raise HybridFitError("Added requirement IDs must be unique.")
    if set(additions_by_id) != set(reported_by_id) - accounted_report_ids:
        raise HybridFitError("Every new requirement needs one additions reason, and additions cannot point elsewhere.")

    rule_requirements = _rule_requirements(context)
    for requirement_id, addition in additions_by_id.items():
        requirement = reported_by_id[requirement_id]
        overlapping_rules = [item for item in rule_requirements if _source_overlaps(requirement, item)]
        if not overlapping_rules and any(node.modifiers.optional for node in _walk_expression(requirement.expression)):
            raise HybridFitError(f"Added requirement {requirement_id} cannot introduce optional nodes.")

    for requirement in report.requirements:
        _requirement_source_check(requirement, job_description)

    # Every baseline constraint remains across source-aligned replacements,
    # including when a correction splits the source into a replacement plus
    # one or more audited additions.
    for baseline_id, disposition in disposition_by_id.items():
        if disposition.disposition == "excluded":
            continue
        original = baseline_by_id[baseline_id]
        overlapping = [item for item in report.requirements if _source_overlaps(item, original)]
        actual_constraints = set().union(
            *(_constraint_inventory(item) for item in overlapping)
        ) if overlapping else set()
        if not _constraint_inventory(original).issubset(actual_constraints):
            raise HybridFitError("A source-aligned correction cannot remove or change baseline constraints.")

    # Every rule-inferred hard constraint in any source sentence remains in
    # the reconciled inventory. This check is grouped by overlapping source
    # ranges so a single sentence may be represented by several requirements.
    for inferred in rule_requirements:
        expected_constraints = _constraint_inventory(inferred, hard_only=True)
        if not expected_constraints:
            continue
        overlapping = [item for item in report.requirements if _source_overlaps(item, inferred)]
        actual_constraints = set().union(
            *(_constraint_inventory(item, hard_only=True) for item in overlapping)
        ) if overlapping else set()
        if not expected_constraints.issubset(actual_constraints):
            missing_count = len(expected_constraints - actual_constraints)
            raise HybridFitError(
                f"Reconciled source near offset {inferred.source.source_start} omits {missing_count} rule-inferred hard constraint(s)."
            )

    # Reject new typed constraints unless they came from a source-aligned
    # baseline or deterministic rule-only extraction. A manual agent cannot
    # invent or soften a hard constraint.
    for requirement in report.requirements:
        allowed: set[str] = set()
        for original in baseline:
            if _source_overlaps(requirement, original):
                allowed.update(_constraint_inventory(original))
        for inferred in rule_requirements:
            if _source_overlaps(requirement, inferred):
                allowed.update(_constraint_inventory(inferred))
        if not _constraint_inventory(requirement).issubset(allowed):
            raise HybridFitError(
                f"Requirement {requirement.id} contains a constraint not grounded in its baseline or deterministic source rules."
            )

    return report.requirements, replacement_for_report


def _current_fields(context: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
    fields = context.get("fields")
    if not isinstance(fields, list):
        raise HybridFitError("Frozen CV fields are missing.")
    return {str(item.get("location", {}).get("field_path")): item for item in fields if isinstance(item, Mapping)}


def _validated_citation(
    context: Mapping[str, object],
    citation: CVLocation,
) -> CVLocation:
    fields = _current_fields(context)
    candidate = citation.model_dump(mode="json")
    field_path = citation.field_path
    field = fields.get(field_path)
    if field is None:
        remap = context.get("path_remap", {})
        if isinstance(remap, Mapping):
            target = remap.get(field_path)
            if isinstance(target, Mapping):
                candidate["field_path"] = target.get("field_path")
                candidate["section_id"] = target.get("section_id")
                candidate["section_type"] = target.get("section_type")
                candidate["entry_id"] = target.get("entry_id")
                field_path = str(target.get("field_path"))
                field = fields.get(field_path)
    if field is None:
        raise HybridFitError(f"CV citation path {citation.field_path} is not in the frozen CV snapshot.")
    current_location = dict(field.get("location") or {})
    for key in ("section_id", "section_type", "entry_id", "field_path"):
        if candidate.get(key) != current_location.get(key):
            raise HybridFitError(f"CV citation {citation.field_path} does not match the frozen field location.")
    excerpt = str(candidate.get("excerpt", ""))
    text = str(field.get("text", ""))
    if not excerpt or excerpt not in text:
        raise HybridFitError(f"CV citation excerpt at {field_path} must be an exact substring of that field.")
    return CVLocation.model_validate(candidate)


def _validate_assessments(
    context: Mapping[str, object],
    report: HybridReport,
) -> tuple[dict[str, LeafAssessment], list[CVLocation]]:
    expected = _leaf_ids(report.requirements)
    by_id = {item.leaf_id: item for item in report.assessments}
    if len(by_id) != len(report.assessments):
        raise HybridFitError("Leaf assessments must have unique IDs.")
    if set(by_id) != set(expected):
        missing = sorted(set(expected) - set(by_id))
        extra = sorted(set(by_id) - set(expected))
        raise HybridFitError(f"Every reconciled leaf needs exactly one assessment (missing={missing}, extra={extra}).")

    fields = _current_fields(context)
    normalized: dict[str, LeafAssessment] = {}
    all_citations: list[CVLocation] = []
    for leaf_id, assessment in by_id.items():
        citations = [_validated_citation(context, item) for item in assessment.citations]
        if context.get("cv_missing") and citations:
            raise HybridFitError("Citations cannot be supplied when no CV is linked.")
        if assessment.status in {EvidenceStatus.SUPPORTED, EvidenceStatus.PARTIAL, EvidenceStatus.CONFLICTING} and not citations:
            raise HybridFitError(f"Leaf {leaf_id} needs an exact CV citation for {assessment.status.value} status.")
        if context.get("cv_missing") and assessment.status in {
            EvidenceStatus.SUPPORTED,
            EvidenceStatus.PARTIAL,
            EvidenceStatus.CONFLICTING,
        }:
            raise HybridFitError(f"Leaf {leaf_id} cannot have {assessment.status.value} status without a linked CV.")
        normalized_assessment = assessment.model_copy(update={"citations": citations})
        normalized[leaf_id] = normalized_assessment
        all_citations.extend(citations)
    return normalized, all_citations


def _automatic_evidence_by_leaf(
    requirements: Sequence[Requirement],
    cv: object,
    as_of: date,
) -> dict[str, list[Evidence]]:
    leaf_ids = sorted(_leaf_ids(requirements), key=len, reverse=True)
    result: dict[str, list[Evidence]] = {leaf_id: [] for leaf_id in leaf_ids}
    constrained: list[Requirement] = []
    for index, requirement in enumerate(requirements, start=1):
        constrained.extend(
            requirement.model_copy(update={"id": f"constraint-eval-{index}-{leaf_index}", "expression": leaf})
            for leaf_index, leaf in enumerate(_leaf_nodes([requirement]), start=1)
            if leaf.constraints
        )
    if not constrained:
        return result
    automatic = evaluate_semantic_coverage(constrained, cv, as_of=as_of)
    for evidence in automatic.evidence:
        for leaf_id in leaf_ids:
            prefix = f"ev-{leaf_id}-"
            if evidence.id.startswith(prefix) and evidence.id[len(prefix) :].isdigit():
                result[leaf_id].append(evidence)
                break
    return result


def _constraint_statuses(leaf: RequirementLeaf, evidence: Sequence[Evidence]) -> list[ConstraintEvidence]:
    result: list[ConstraintEvidence] = []
    for constraint in leaf.constraints:
        observed = [
            item
            for bundle in evidence
            for item in bundle.constraints
            if item.constraint_id == constraint.id
        ]
        if any(item.status is EvidenceStatus.CONFLICTING for item in observed):
            status = EvidenceStatus.CONFLICTING
        elif any(item.status is EvidenceStatus.PARTIAL for item in observed):
            status = EvidenceStatus.PARTIAL
        elif observed and all(item.status is EvidenceStatus.SUPPORTED for item in observed):
            status = EvidenceStatus.SUPPORTED
        elif any(item.status is EvidenceStatus.NOT_EVIDENCED for item in observed):
            status = EvidenceStatus.NOT_EVIDENCED
        else:
            status = EvidenceStatus.UNVERIFIABLE
        result.append(
            ConstraintEvidence(
                constraint_id=constraint.id,
                status=status,
                evidence_text=next((item.evidence_text for item in observed if item.evidence_text), None),
                observation=next((item.observation for item in observed if item.observation), None),
            )
        )
    return result


def _manual_evidence(
    leaf: RequirementLeaf,
    assessment: LeafAssessment,
    constraint_evidence: list[ConstraintEvidence],
    automatic_evidence: Sequence[Evidence],
) -> tuple[list[Evidence], set[str]]:
    unverifiable: set[str] = set()
    locations = assessment.citations
    deterministic_conflict = any(
        item.status is EvidenceStatus.CONFLICTING
        for bundle in automatic_evidence
        for item in bundle.constraints
    )
    if not locations and assessment.status in {EvidenceStatus.NOT_EVIDENCED, EvidenceStatus.UNVERIFIABLE}:
        conflicting_bundle = next(
            (
                bundle
                for bundle in automatic_evidence
                if any(item.status is EvidenceStatus.CONFLICTING for item in bundle.constraints)
            ),
            None,
        )
        if conflicting_bundle is not None:
            locations = conflicting_bundle.locations
    if assessment.status in {EvidenceStatus.NOT_EVIDENCED, EvidenceStatus.UNVERIFIABLE} and not deterministic_conflict:
        if assessment.status is EvidenceStatus.UNVERIFIABLE:
            unverifiable.add(leaf.id)
        return [], unverifiable
    if not locations:
        if assessment.status is EvidenceStatus.UNVERIFIABLE:
            unverifiable.add(leaf.id)
        return [], unverifiable

    concept_status = assessment.status
    expectation_status = assessment.status
    # Positive deterministic constraints may cap a manual positive judgment,
    # but must never promote the agent's negative or unknown category.
    if assessment.status in {EvidenceStatus.NOT_EVIDENCED, EvidenceStatus.UNVERIFIABLE}:
        constraint_evidence = [
            item for item in constraint_evidence if item.status is EvidenceStatus.CONFLICTING
        ]
    evidence = Evidence(
        id=f"ev-{leaf.id}-001",
        locations=locations,
        concept_status=concept_status,
        expectation_status=expectation_status,
        constraints=constraint_evidence,
        confidence=0.5,
        method=EvidenceMethod.AGENT_ANNOTATION,
        strength=(
            EvidenceStrength.DIRECT_DEMONSTRATION
            if assessment.status is EvidenceStatus.SUPPORTED
            else EvidenceStrength.PARTIAL_TRANSFER
            if assessment.status is EvidenceStatus.PARTIAL
            else EvidenceStrength.UNSUPPORTED
        ),
    )
    return [evidence], unverifiable


def _evaluate_manual(
    requirements: Sequence[Requirement],
    assessments: Mapping[str, LeafAssessment],
    cv: object,
    as_of: date,
) -> tuple[SemanticAnalysis, dict[str, list[ConstraintEvidence]]]:
    automatic_by_leaf = _automatic_evidence_by_leaf(requirements, cv, as_of)
    evidence_by_node: dict[str, list[Evidence]] = {}
    constraints_by_leaf: dict[str, list[ConstraintEvidence]] = {}
    unverifiable: set[str] = set()
    serialized_evidence: list[Evidence] = []
    for leaf in _leaf_nodes(requirements):
        assessment = assessments[leaf.id]
        deterministic_constraints = _constraint_statuses(leaf, automatic_by_leaf[leaf.id])
        constraints_by_leaf[leaf.id] = deterministic_constraints
        evidence, unknown = _manual_evidence(
            leaf,
            assessment,
            deterministic_constraints,
            automatic_by_leaf[leaf.id],
        )
        evidence_by_node[leaf.id] = evidence
        unverifiable.update(unknown)
        serialized_evidence.extend(evidence)
    evaluations = [
        evaluate_requirement(requirement, evidence_by_node, unverifiable_node_ids=unverifiable)
        for requirement in requirements
    ]
    return (
        SemanticAnalysis(
            status=AnalysisStatus.EVALUATED,
            requirements=evaluations,
            evidence=serialized_evidence,
        ),
        constraints_by_leaf,
    )


def _validate_inventory_review(context: Mapping[str, object], report: HybridReport) -> None:
    if not report.inventory_complete:
        return
    baseline = _baseline_requirements(context)
    required_ids = set(item.id for item in baseline)
    required_ids.update(item.id for item in report.requirements)
    delta = context.get("delta", {})
    if isinstance(delta, Mapping) and delta.get("requires_assessment_review"):
        required_ids.update(str(item) for item in delta.get("affected_requirement_ids", []))
    reviewed = set(report.reviewed_requirement_ids)
    if len(reviewed) != len(report.reviewed_requirement_ids):
        raise HybridFitError("reviewed_requirement_ids must be unique.")
    if not required_ids.issubset(reviewed):
        missing = sorted(required_ids - reviewed)
        raise HybridFitError(f"Complete inventory requires explicit review of every requirement ID: {missing}.")


def assess_report(context: dict, report: dict) -> dict[str, object]:
    """Validate, reconcile and deterministically score a manual report.

    Agent-supplied statuses remain manual judgments. CV citation validation
    checks exact snapshot paths and excerpts; it cannot prove entailment.
    Existing deterministic scanner constraint checks can lower a claimed
    status when a hard constraint is conflicting, missing or unverifiable.
    """

    if not isinstance(context, Mapping) or context.get("version") != HYBRID_FIT_VERSION:
        raise HybridFitError("Unsupported or missing hybrid fit context.")
    if not isinstance(report, Mapping):
        raise HybridFitError("A closed hybrid report object is required.")
    try:
        canonical = HybridReport.model_validate(report)
    except ValidationError as exc:
        safe_errors = [
            {"loc": item.get("loc", []), "type": item.get("type", "validation_error")}
            for item in exc.errors(include_input=False)[:20]
        ]
        raise HybridFitError("schema invalid", code="schema_invalid", diagnostics=safe_errors) from exc
    if canonical.context_hash != context.get("context_hash"):
        raise HybridFitError("stale context", code="context_stale")

    # The client does not choose score weights. Normalize before validating a
    # correction: candidate expectations receive the scanner's 0.5 weight;
    # all other requirement classes receive 1.0.
    canonical = canonical.model_copy(
        update={
            "requirements": [
                item.model_copy(update={"weight": _canonical_weight(item)})
                for item in canonical.requirements
            ]
        }
    )

    _validate_inventory_review(context, canonical)
    requirements, _replacement_for_report = _validate_reconciliation(context, canonical)
    assessments, _ = _validate_assessments(context, canonical)
    as_of = date.fromisoformat(str(context["as_of"]))
    cv = _cv_object({"sections": []} if context.get("cv_missing") else _context_to_cv(context))
    analysis, deterministic_constraints_by_leaf = _evaluate_manual(requirements, assessments, cv, as_of)
    score = score_semantic_analysis(analysis, requirements)
    diagnostics = list(context.get("diagnostics", []))
    score_allowed = canonical.inventory_complete and not bool(context.get("cv_missing"))
    if not canonical.inventory_complete:
        diagnostics.append("Inventory review is incomplete; numeric job fit is withheld.")
    if context.get("cv_missing"):
        diagnostics.append("No CV is linked; numeric job fit is withheld.")
    if not score_allowed:
        score = score.model_copy(update={"status": ScoreStatus.UNAVAILABLE, "job_fit": None})
    elif score.status is ScoreStatus.INSUFFICIENT_SCORABLE_EVIDENCE:
        fraction = score.evidence_scorable_fraction or 0.0
        diagnostics.append(
            f"Only {fraction:.0%} of classified requirement weight is scorable; the scanner score requires at least 70%."
        )
    analysis = analysis.model_copy(update={"summary": score})
    canonical_dump = canonical.model_dump(mode="json")
    effective_status_by_leaf: dict[str, EvidenceStatus] = {}

    def collect_leaf_statuses(evaluation: ExpressionEvaluation) -> None:
        if evaluation.node_id in assessments:
            effective_status_by_leaf[evaluation.node_id] = evaluation.status
        for child in evaluation.children:
            collect_leaf_statuses(child)

    for requirement_evaluation in analysis.requirements:
        collect_leaf_statuses(requirement_evaluation.expression)
    effective_leaf_assessments = [
        {
            "leaf_id": item.leaf_id,
            "agent_status": item.status.value,
            "status": effective_status_by_leaf.get(item.leaf_id, item.status).value,
            "effective_status": effective_status_by_leaf.get(item.leaf_id, item.status).value,
            "reason": item.reason,
            "citations": [citation.model_dump(mode="json") for citation in item.citations],
            "deterministic_constraints": [
                constraint.model_dump(mode="json")
                for constraint in deterministic_constraints_by_leaf.get(item.leaf_id, [])
            ],
        }
        for item in canonical.assessments
    ]
    summary = score.model_dump(mode="json")
    return {
        "version": HYBRID_FIT_VERSION,
        "context_hash": canonical.context_hash,
        "status": "complete" if score_allowed else "partial",
        "inventory_complete": canonical.inventory_complete,
        "score_available": score.status is ScoreStatus.AVAILABLE,
        "job_fit": score.job_fit,
        "summary": summary,
        "score": summary,
        "assessment_source": "manual_agent",
        "analysis": analysis.model_dump(mode="json"),
        "agent_assessments": [item.model_dump(mode="json") for item in canonical.assessments],
        "effective_leaf_assessments": effective_leaf_assessments,
        "report": canonical_dump,
        "canonical_report": canonical_dump,
        "diagnostics": diagnostics,
    }


def _context_to_cv(context: Mapping[str, object]) -> dict[str, object]:
    """Return the original scanner payload frozen by snapshot_context."""

    raw = context.get("cv_snapshot")
    if isinstance(raw, Mapping):
        return dict(raw)
    raise HybridFitError("The frozen context has no canonical CV snapshot.", code="context_schema_invalid")


__all__ = [
    "HYBRID_FIT_VERSION",
    "AddedRequirement",
    "BaselineDisposition",
    "HybridFitError",
    "HybridFitValidationError",
    "HybridReport",
    "LeafAssessment",
    "assess_report",
    "context_is_current",
    "snapshot_context",
]
