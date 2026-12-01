from app.scanner.requirements import (
    DegreeConstraint,
    ExperienceDurationConstraint,
    GeographicEligibilityConstraint,
    LanguageProficiencyConstraint,
    MinimumYearsConstraint,
    NumericThresholdConstraint,
    RequirementFamily,
    RequirementImportance,
    WorkAuthorizationConstraint,
)
from app.scanner.engine.contracts import (
    ConceptSpan,
    ConstraintSpan,
    ObligationClassification,
    SentenceUnit,
)
from app.scanner.engine.validators import (
    parse_constraint_span,
    parse_duration_bounds,
    validate_classification,
)


def _classification(
    source_text: str,
    *,
    concept_spans: list[ConceptSpan] | None = None,
    constraint_spans: list[ConstraintSpan] | None = None,
    candidate_facing: bool = True,
    sentence_text: str | None = None,
) -> ObligationClassification:
    return ObligationClassification(
        sentence=SentenceUnit(
            text=sentence_text if sentence_text is not None else source_text,
            start=0,
            end=len(source_text),
        ),
        candidate_facing=candidate_facing,
        confidence=0.9,
        importance=RequirementImportance.REQUIRED,
        family=RequirementFamily.TECHNICAL_SKILL,
        concept_spans=concept_spans or [],
        constraint_spans=constraint_spans or [],
    )


def _span(kind: str, text: str) -> ConstraintSpan:
    return ConstraintSpan(kind=kind, text=text, start=0, end=len(text))


def test_valid_classification_passes() -> None:
    source = "Experience with Python is required."
    start = source.index("Python")
    classification = _classification(
        source,
        concept_spans=[
            ConceptSpan(
                text="Python",
                start=start,
                end=start + len("Python"),
                confidence=0.9,
            )
        ],
    )

    report = validate_classification(source, classification)

    assert report.valid is True
    assert report.errors == []


def test_sentence_range_mismatch_detected() -> None:
    source = "Experience with Python is required."
    classification = _classification(source, sentence_text="Experience with Java is required.")

    report = validate_classification(source, classification)

    assert report.valid is False
    assert "sentence_range_mismatch" in report.errors


def test_non_candidate_with_spans_flagged() -> None:
    source = "This is a team description."
    start = source.index("team")
    classification = _classification(
        source,
        candidate_facing=False,
        concept_spans=[
            ConceptSpan(
                text="team",
                start=start,
                end=start + len("team"),
                confidence=0.8,
            )
        ],
    )

    report = validate_classification(source, classification)

    assert report.valid is False
    assert "non_candidate_has_spans" in report.errors


def test_duplicate_concept_span_flagged() -> None:
    source = "Python and Python."
    first = source.index("Python")
    second = source.index("Python", first + 1)
    classification = _classification(
        source,
        concept_spans=[
            ConceptSpan(text="Python", start=first, end=first + 6, confidence=0.9),
            ConceptSpan(text="Python", start=second, end=second + 6, confidence=0.9),
        ],
    )

    report = validate_classification(source, classification)

    assert report.valid is False
    assert "duplicate_concept_span" in report.errors


def test_parse_minimum_years() -> None:
    plus = parse_constraint_span(_span("minimum_years", "5+ years of experience"), constraint_id="c-1")
    assert isinstance(plus, MinimumYearsConstraint)
    assert plus.years == 5.0
    assert plus.operator == "gte"

    more_than = parse_constraint_span(_span("minimum_years", "More than three years"), constraint_id="c-2")
    assert isinstance(more_than, MinimumYearsConstraint)
    assert more_than.years == 3.0
    assert more_than.operator == "gt"


def test_parse_experience_duration_range() -> None:
    parsed = parse_constraint_span(
        _span("experience_duration", "3-5 years of professional experience"),
        constraint_id="c-3",
    )

    assert isinstance(parsed, ExperienceDurationConstraint)
    assert parsed.min_years == 3.0
    assert parsed.max_years == 5.0
    assert "professional experience" in parsed.allowed_evidence_sources


def test_parse_degree_ranks() -> None:
    bachelor = parse_constraint_span(_span("degree", "Bachelor of Science"), constraint_id="c-4")
    assert isinstance(bachelor, DegreeConstraint)
    assert bachelor.level == "bachelor"

    doctorate = parse_constraint_span(_span("degree", "PhD in anything"), constraint_id="c-5")
    assert isinstance(doctorate, DegreeConstraint)
    assert doctorate.level == "doctorate"

    master = parse_constraint_span(_span("degree", "master's degree"), constraint_id="c-6")
    assert isinstance(master, DegreeConstraint)
    assert master.level == "master"


def test_parse_language() -> None:
    parsed = parse_constraint_span(_span("language", "Fluent English required"), constraint_id="c-7")

    assert isinstance(parsed, LanguageProficiencyConstraint)
    assert parsed.language == "English"


def test_parse_geographic() -> None:
    parsed = parse_constraint_span(
        _span("geographic", "Must be located in Toronto or Vancouver"),
        constraint_id="c-8",
    )

    assert isinstance(parsed, GeographicEligibilityConstraint)
    assert parsed.locations == ["Toronto", "Vancouver"]
    assert parsed.relation == "any"


def test_parse_unparseable_returns_none() -> None:
    parsed = parse_constraint_span(_span("minimum_years", "no duration here"), constraint_id="c-9")

    assert parsed is None


def test_parse_work_authorization_passthrough() -> None:
    parsed = parse_constraint_span(
        _span("work_authorization", "Authorized to work in Canada"),
        constraint_id="c-10",
    )

    assert isinstance(parsed, WorkAuthorizationConstraint)
    assert parsed.id == "c-10"
    assert parsed.jurisdiction == "Canada"


def test_parse_numeric_threshold_passthrough() -> None:
    parsed = parse_constraint_span(
        _span("numeric", "At least 50 Mbps internet speed"),
        constraint_id="c-11",
    )

    assert isinstance(parsed, NumericThresholdConstraint)
    assert parsed.id == "c-11"
    assert parsed.operator == "gte"
    assert parsed.value == 50.0


def test_parse_duration_bounds_shapes() -> None:
    assert parse_duration_bounds("5+ years of experience") == {
        "years": 5.0,
        "operator": "gte",
        "min_years": None,
        "max_years": None,
        "approximate": False,
    }
    assert parse_duration_bounds("3 to 5 years")["min_years"] == 3.0
    assert parse_duration_bounds("3 to 5 years")["max_years"] == 5.0
    approximate = parse_duration_bounds("approximately 4 years")
    assert approximate["years"] == 4.0
    assert approximate["approximate"] is True
    assert parse_duration_bounds("no duration here")["years"] is None
