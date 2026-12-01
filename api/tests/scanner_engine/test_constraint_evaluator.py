"""Focused tests for the deterministic scanner2 constraint evaluator."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import Settings
from app.scanner.cv_text import CVTextField
from app.scanner.requirements import (
    CertificationConstraint,
    Concept,
    DegreeConstraint,
    Expectation,
    ExpectationKind,
    GeographicEligibilityConstraint,
    MinimumYearsConstraint,
    RequirementLeaf,
    WorkAuthorizationConstraint,
)
from app.scanner.results import EvidenceStatus
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.constraint_evaluator import (
    DeterministicConstraintEvaluator,
    evaluate_leaf_constraints,
)
from app.scanner.engine.runtime import build_scanner2_pipeline


def _field(
    section_type: str,
    field_key: str,
    text: str,
    *,
    entry_id: str = "entry-0",
    entry_index: int = 0,
) -> CVTextField:
    return CVTextField(
        section_id=f"{section_type}-1",
        section_type=section_type,
        entry_id=entry_id,
        field_path=f"sections[0].entries[{entry_index}].fields[{field_key}]",
        field_key=field_key,
        text=text,
    )


def _leaf(*constraints: object) -> RequirementLeaf:
    return RequirementLeaf(
        kind="leaf",
        id="req-001-l1",
        concept=Concept(name="Python", confidence=0.9),
        expectation=Expectation(kind=ExpectationKind.PRACTICAL_USE, confidence=0.9),
        constraints=list(constraints),  # type: ignore[arg-type]
        confidence=0.9,
    )


def _years(constraint_years: float, *fields: CVTextField) -> object:
    constraint = MinimumYearsConstraint(
        id="req-001-c1",
        kind="minimum_years",
        years=constraint_years,
        source_text=f"{constraint_years}+ years of experience",
        confidence=0.9,
    )
    (evidence,) = evaluate_leaf_constraints(_leaf(constraint), list(fields))
    return evidence


def _dated_entry(
    start: str, end: str, *, entry_id: str, entry_index: int
) -> list[CVTextField]:
    return [
        _field(
            "experience",
            "start_date",
            start,
            entry_id=entry_id,
            entry_index=entry_index,
        ),
        _field(
            "experience", "end_date", end, entry_id=entry_id, entry_index=entry_index
        ),
    ]


def test_minimum_years_supported() -> None:
    fields = [
        *_dated_entry("2018-01-01", "2020-01-01", entry_id="job-1", entry_index=0),
        *_dated_entry("2020-01-01", "2022-01-01", entry_id="job-2", entry_index=1),
    ]

    evidence = _years(3.0, *fields)

    assert evidence.status is EvidenceStatus.SUPPORTED
    assert evidence.observation == "meets_minimum"
    assert "documented years" in (evidence.evidence_text or "")
    assert "2018-01-01" in (evidence.evidence_text or "")
    assert "2022-01-01" in (evidence.evidence_text or "")


def test_minimum_years_conflicting() -> None:
    fields = _dated_entry("2020-01-01", "2021-01-01", entry_id="job-1", entry_index=0)

    evidence = _years(2.0, *fields)

    assert evidence.status is EvidenceStatus.CONFLICTING
    assert evidence.observation == "below_minimum"


def test_bare_year_dates_counted() -> None:
    fields = _dated_entry("2019", "2021", entry_id="job-1", entry_index=0)

    evidence = _years(2.5, *fields)

    assert evidence.status is EvidenceStatus.SUPPORTED
    assert evidence.observation == "meets_minimum"
    assert "2021-12-31" in (evidence.evidence_text or "")
    match = re.search(r"([\d.]+) documented years", evidence.evidence_text or "")
    assert match is not None
    assert 2.9 <= float(match.group(1)) <= 3.1


def test_degree_bsc_recognized() -> None:
    constraint = DegreeConstraint(
        id="req-001-c1",
        kind="degree",
        level="bachelor",
        source_text="Bachelor's degree required",
        confidence=0.9,
    )
    fields = [_field("education", "degree", "B.Sc. Computer Science")]

    (evidence,) = evaluate_leaf_constraints(_leaf(constraint), fields)

    assert evidence.status is EvidenceStatus.SUPPORTED
    assert evidence.observation == "degree_level_match"


def test_degree_conflicting_below() -> None:
    constraint = DegreeConstraint(
        id="req-001-c1",
        kind="degree",
        level="master",
        source_text="Master's degree required",
        confidence=0.9,
    )
    fields = [_field("education", "degree", "Associate of Science")]

    (evidence,) = evaluate_leaf_constraints(_leaf(constraint), fields)

    assert evidence.status is EvidenceStatus.CONFLICTING
    assert evidence.observation == "degree_level_below_requirement"


def test_certification_phrase() -> None:
    constraint = CertificationConstraint(
        id="req-001-c1",
        kind="certification",
        name="AWS Certified Solutions Architect",
        source_text="AWS Certified Solutions Architect required",
        confidence=0.9,
    )
    present = [_field("certifications", "name", "AWS Certified Solutions Architect - Associate")]
    absent = [_field("certifications", "name", "CompTIA Security+")]

    (supported,) = evaluate_leaf_constraints(_leaf(constraint), present)
    (missing,) = evaluate_leaf_constraints(_leaf(constraint), absent)

    assert supported.status is EvidenceStatus.SUPPORTED
    assert "AWS Certified Solutions Architect" in (supported.evidence_text or "")
    assert missing.status is EvidenceStatus.NOT_EVIDENCED


def test_work_authorization_negated() -> None:
    constraint = WorkAuthorizationConstraint(
        id="req-001-c1",
        kind="work_authorization",
        jurisdiction="Canada",
        source_text="Must be authorized to work in Canada",
        confidence=0.9,
    )
    fields = [_field("profile", "summary", "I am not authorized to work in Canada.")]

    (evidence,) = evaluate_leaf_constraints(_leaf(constraint), fields)

    assert evidence.status is EvidenceStatus.CONFLICTING
    assert evidence.status is not EvidenceStatus.SUPPORTED
    assert evidence.observation == "authorization_denied"


def test_geographic_relation_all() -> None:
    constraint = GeographicEligibilityConstraint(
        id="req-001-c1",
        kind="geographic_eligibility",
        locations=["Toronto", "Berlin"],
        relation="all",
        source_text="Must be based in Toronto and Berlin",
        confidence=0.9,
    )
    both = [
        _field("profile", "location", "Toronto, Canada", entry_id=None),
        _field("profile", "location", "Berlin, Germany", entry_id=None),
    ]
    only_one = [_field("profile", "location", "Toronto, Canada", entry_id=None)]

    (supported,) = evaluate_leaf_constraints(_leaf(constraint), both)
    (missing,) = evaluate_leaf_constraints(_leaf(constraint), only_one)

    assert supported.status is EvidenceStatus.SUPPORTED
    assert missing.status is EvidenceStatus.NOT_EVIDENCED
    assert missing.observation == "missing_required_location"


def test_evaluator_wired_in_pipeline(tmp_path: Path) -> None:
    settings = Settings(
        scanner2_classifier_model="stub/local-classifier",
        scanner2_classifier_dir=str(tmp_path / "missing-classifier"),
        scanner2_nli_dir=str(tmp_path / "missing-nli"),
        scanner2_embedding_model="",
    )

    pipeline = build_scanner2_pipeline(
        settings,
        classifier_model_loader=lambda descriptor: FakeObligationClassifier([]),
        judge_factory=lambda: object(),
    )

    assert isinstance(pipeline.constraint_evaluator, DeterministicConstraintEvaluator)
