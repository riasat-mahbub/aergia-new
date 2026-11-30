"""Deterministic constraint evaluation for scanner2 requirement leaves.

This module reimplements the constraint verdicts formerly produced inside
``app.scanner.matching`` without importing its private helpers.  Shared,
source-grounded utilities stay in ``app.scanner.constraint_matching``.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime

from app.scanner.constraint_matching import (
    duration_source_is_allowed,
    evaluate_numeric_threshold,
)
from app.scanner.matching import CVTextField
from app.scanner.requirements import (
    CertificationConstraint,
    DegreeConstraint,
    ExperienceDurationConstraint,
    GeographicEligibilityConstraint,
    LanguageProficiencyConstraint,
    MinimumYearsConstraint,
    NumericThresholdConstraint,
    RequirementLeaf,
    WorkAuthorizationConstraint,
)
from app.scanner.results import ConstraintEvidence, EvidenceStatus

_MAX_EVIDENCE_CHARS = 2_000
_DASHES = str.maketrans({char: "-" for char in "‐‑‒–—―−﹘﹣－"})
_EXPERIENCE_SECTIONS = frozenset({"experience", "work_experience"})
_EXTRA_DURATION_SECTIONS = frozenset({"projects", "project", "education"})
_DEGREE_TITLE_FIELDS = frozenset({"degree", "title", "credential", "qualification"})
_DEGREE_STUDY_FIELDS = frozenset(
    {"field", "field_of_study", "major", "program", "specialization", "concentration"}
)
_DEGREE_FIELD_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "degree",
        "in",
        "of",
        "the",
        "bachelor",
        "bachelors",
        "master",
        "masters",
        "associate",
        "undergraduate",
        "doctoral",
        "doctorate",
        "college",
        "cegep",
        "diploma",
    }
)
_DOCTORATE_RE = re.compile(r"\b(?:ph\.?\s?d|doctorate|doctoral|doctor\s+of)\b", re.I)
_MASTER_RE = re.compile(
    r"\b(?:master(?:'?s)?|m\.?\s?s\.?\s?c|m\.?\s?eng|mba|m\.?\s?s\b|m\.?\s?a\b)\b",
    re.I,
)
_BACHELOR_RE = re.compile(
    r"\b(?:bachelor(?:'?s)?|undergraduate|b\.?\s?s\.?\s?c|b\.?\s?s\b|"
    r"b\.?\s?eng|b\.?\s?tech|b\.?\s?a\b)\b",
    re.I,
)
_ASSOCIATE_RE = re.compile(r"\b(?:associate(?:'?s)?|diploma)\b", re.I)
_LEVEL_RANK = {
    "basic": 1,
    "elementary": 1,
    "conversational": 2,
    "intermediate": 3,
    "professional": 4,
    "advanced": 4,
    "fluent": 5,
    "native": 6,
    "bilingual": 6,
}
_LEVEL_RE = re.compile(
    r"\b(?:basic|elementary|conversational|intermediate|professional|advanced|fluent|native|bilingual)\b",
    re.I,
)
_WORK_AUTH_CUE_RE = re.compile(r"\b(?:authori[sz]ed|eligible|right)\s+to\s+work\b", re.I)
_WORK_AUTH_NEGATIVE_RE = re.compile(
    r"\b(?:not|never|no\s+longer)\s+(?:legally\s+)?(?:authori[sz]ed|eligible)\b|"
    r"\bno\s+(?:legal\s+)?right\s+to\s+work\b",
    re.I,
)
_SPONSORSHIP_FREE_RE = re.compile(
    r"\b(?:without\s+(?:visa\s+)?sponsorship|no\s+(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:needed|required))\b|"
    r"\b(?:do\s+not|don't|will\s+not|won't)\s+(?:need|require)\s+(?:visa\s+)?sponsorship\b",
    re.I,
)
_SPONSORSHIP_REQUIRED_RE = re.compile(
    r"\b(?:need|require|requires|requiring)\s+(?:visa\s+)?sponsorship\b", re.I
)
_SPONSORSHIP_UNCERTAIN_RE = re.compile(
    r"\b(?:may|might|could|possibly|unsure|uncertain|whether|if)\b.{0,60}"
    r"\b(?:need|require|requires|requiring)\s+(?:visa\s+)?sponsorship\b",
    re.I,
)
_BASED_CUE_RE = re.compile(r"\b(?:based|located|resid\w*|living)\s+in\b", re.I)
_NEGATION_RE = re.compile(
    r"\b(?:no|never|without|did\s+not|didn't|does\s+not|doesn't|do\s+not|don't|"
    r"was\s+not|wasn't|were\s+not|weren't|has\s+not|hasn't|have\s+not|haven't|"
    r"had\s+not|hadn't|not\s+yet|failed\s+to)\b",
    re.I,
)
_FUTURE_INTENT_RE = re.compile(
    r"\b(?:plan(?:s|ned|ning)?|intend(?:s|ed|ing)?|hope(?:s|d|ful)?|aim(?:s|ed|ing)?|"
    r"will|would|may|might|could|expect(?:s|ed|ing)?|look\s+forward\s+to)\b"
    r"(?:\s+\w+){0,7}\s*$",
    re.I,
)
_FUTURE_COMPLETION_RE = re.compile(
    r"\b(?:next\s+(?:year|quarter|month|week)|in\s+the\s+future|in\s+coming\s+"
    r"months?|planned\s+for\s+later)\b",
    re.I,
)


def _clip(value: str | None) -> str | None:
    if value is None:
        return None
    return value[:_MAX_EVIDENCE_CHARS]


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).translate(_DASHES).casefold()
    return " ".join(normalized.split())


def _contains_phrase(haystack: str, needle: str) -> bool:
    normalized_haystack = _normalize(haystack)
    normalized_needle = _normalize(needle)
    if not normalized_needle:
        return False
    pattern = rf"(?<![\w]){re.escape(normalized_needle)}(?![\w])"
    return re.search(pattern, normalized_haystack) is not None


def _parse_date(value: str, *, end: bool = False) -> date | None:
    value = value.strip()
    if not value:
        return None
    for pattern in ("%Y-%m-%d", "%Y-%m", "%B %Y", "%b %Y", "%Y"):
        try:
            parsed = datetime.strptime(value[:20], pattern).date()
        except ValueError:
            continue
        if pattern == "%Y":
            # A bare year is the whole year: do not collapse the end date to
            # January 1 and undercount year-only ranges.
            return date(parsed.year, 12, 31) if end else date(parsed.year, 1, 1)
        if pattern == "%Y-%m" and end:
            last_day = calendar.monthrange(parsed.year, parsed.month)[1]
            return date(parsed.year, parsed.month, last_day)
        return parsed
    return None


def _group_key(field: CVTextField) -> tuple[str, str]:
    if field.entry_id:
        return field.section_type, field.entry_id
    return field.section_type, field.field_path


def _field_groups(fields: Sequence[CVTextField]) -> list[list[CVTextField]]:
    grouped: dict[tuple[str, str], list[CVTextField]] = defaultdict(list)
    for field in fields:
        grouped[_group_key(field)].append(field)
    return list(grouped.values())


def _year_intervals(
    fields: Sequence[CVTextField],
    *,
    constraint: ExperienceDurationConstraint | None,
    as_of: date,
) -> tuple[list[tuple[date, date]], list[CVTextField]]:
    intervals: list[tuple[date, date]] = []
    relevant: list[CVTextField] = []
    section_types = set(_EXPERIENCE_SECTIONS)
    if constraint is not None and constraint.allowed_evidence_sources:
        section_types |= _EXTRA_DURATION_SECTIONS
    for group in _field_groups(fields):
        if group[0].section_type not in section_types:
            continue
        if constraint is not None and not duration_source_is_allowed(constraint, group):
            continue
        values = {field.field_key.casefold(): field.text.strip() for field in group}
        start = _parse_date(values.get("start_date", values.get("start", "")))
        end_value = values.get("end_date", values.get("end", ""))
        current = values.get("current", "").casefold() in {"true", "yes", "1", "current"}
        end = as_of if current else _parse_date(end_value, end=True)
        if start is None or end is None:
            continue
        bounded_end = min(end, as_of)
        if bounded_end >= start:
            intervals.append((start, bounded_end))
            relevant.extend(group)
    return intervals, relevant


def _merged_intervals(intervals: Sequence[tuple[date, date]]) -> list[tuple[date, date]]:
    merged: list[tuple[date, date]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _merged_years(intervals: Sequence[tuple[date, date]]) -> float:
    return sum((end - start).days for start, end in _merged_intervals(intervals)) / 365.25


def _interval_text(intervals: Sequence[tuple[date, date]]) -> str:
    return ", ".join(f"{start.isoformat()}-{end.isoformat()}" for start, end in _merged_intervals(intervals))


def _evaluate_minimum_years(
    constraint: MinimumYearsConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    as_of = date.today()
    intervals, _matched = _year_intervals(fields, constraint=None, as_of=as_of)
    if not intervals:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.UNVERIFIABLE,
            evidence_text=None,
            observation="duration_unknown",
        )
    years = _merged_years(intervals)
    met = years > constraint.years if constraint.operator == "gt" else years >= constraint.years
    evidence_text = (
        f"{years:.1f} documented years from {_interval_text(intervals)}; "
        f"requirement is {constraint.operator} {constraint.years:g} years."
    )
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=EvidenceStatus.SUPPORTED if met else EvidenceStatus.CONFLICTING,
        evidence_text=_clip(evidence_text),
        observation="meets_minimum" if met else "below_minimum",
    )


def _evaluate_experience_duration(
    constraint: ExperienceDurationConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    as_of = date.today()
    intervals, _matched = _year_intervals(fields, constraint=constraint, as_of=as_of)
    if not intervals:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.UNVERIFIABLE,
            evidence_text=None,
            observation="duration_unknown",
        )
    years = _merged_years(intervals)
    minimum_met = constraint.min_years is None or (
        years > constraint.min_years
        if constraint.min_operator == "gt"
        else years >= constraint.min_years
    )
    maximum_met = constraint.max_years is None or (
        years < constraint.max_years
        if constraint.max_operator == "lt"
        else years <= constraint.max_years
    )
    if not minimum_met:
        status = EvidenceStatus.CONFLICTING
        observation = "below_minimum"
    elif not maximum_met and constraint.approximate:
        # An approximate upper range describes the posting, not a CV contradiction.
        status = EvidenceStatus.SUPPORTED
        observation = "above_approximate_range"
    elif not maximum_met:
        status = EvidenceStatus.CONFLICTING
        observation = "above_maximum"
    else:
        status = EvidenceStatus.SUPPORTED
        observation = "within_range"
    if constraint.min_years is not None and constraint.max_years is not None:
        requirement = f"posting range is {constraint.min_years:g}-{constraint.max_years:g} years"
    else:
        requirement = "posting duration bound"
    evidence_text = (
        f"{years:.1f} documented years from {_interval_text(intervals)}; {requirement}."
    )
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=status,
        evidence_text=_clip(evidence_text),
        observation=observation,
    )


def _degree_rank(value: str) -> int:
    normalized = _normalize(value)
    if _DOCTORATE_RE.search(normalized):
        return 4
    if _MASTER_RE.search(normalized):
        return 3
    if _BACHELOR_RE.search(normalized):
        return 2
    if _ASSOCIATE_RE.search(normalized):
        return 1
    return 0


def _degree_field_tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", _normalize(value))
        if token not in _DEGREE_FIELD_STOP_WORDS
    }


def _degree_field_matches(required: str, entry_text: str) -> tuple[bool, bool]:
    candidate_tokens = _degree_field_tokens(entry_text)
    if not candidate_tokens:
        return False, False
    alternatives = re.split(r"\s+or\s+|[;/,]", required, flags=re.I)
    required_token_sets = [_degree_field_tokens(item) for item in alternatives]
    required_token_sets = [tokens for tokens in required_token_sets if tokens]
    if not required_token_sets:
        return False, False
    if any(tokens <= candidate_tokens for tokens in required_token_sets):
        return True, True
    if candidate_tokens <= {
        "science",
        "arts",
        "engineering",
        "bsc",
        "msc",
        "ba",
        "bs",
        "ms",
        "beng",
    }:
        return False, False
    return False, True


def _evaluate_degree(
    constraint: DegreeConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    degree_fields = [
        field
        for field in fields
        if field.section_type == "education"
        and field.field_key.casefold() in _DEGREE_TITLE_FIELDS
    ]
    study_fields = [
        field
        for field in fields
        if field.section_type == "education"
        and field.field_key.casefold() in _DEGREE_STUDY_FIELDS
    ]
    required_rank = _degree_rank(constraint.level)
    ranked = [(field, _degree_rank(field.text)) for field in degree_fields]
    ranked = [(field, rank) for field, rank in ranked if rank > 0]
    if not ranked:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.UNVERIFIABLE,
            evidence_text=None,
            observation="no_recognized_degree",
        )
    entry_text = " ".join(
        [field.text for field, _rank in ranked] + [field.text for field in study_fields]
    )
    rank = max(value for _field, value in ranked)
    if rank < required_rank:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.CONFLICTING,
            evidence_text=_clip(entry_text),
            observation="degree_level_below_requirement",
        )
    if constraint.field_of_study:
        field_met, field_present = _degree_field_matches(constraint.field_of_study, entry_text)
        if field_met:
            status = EvidenceStatus.SUPPORTED
            observation = "degree_level_and_field_match"
        elif field_present:
            status = EvidenceStatus.CONFLICTING
            observation = "degree_field_mismatch"
        else:
            status = EvidenceStatus.NOT_EVIDENCED
            observation = "degree_field_not_documented"
    else:
        status = EvidenceStatus.SUPPORTED
        observation = "degree_level_match"
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=status,
        evidence_text=_clip(entry_text),
        observation=observation,
    )


def _evaluate_certification(
    constraint: CertificationConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    candidates = [
        field
        for field in fields
        if field.section_type in {"certifications", "education", "experience", "projects"}
    ]
    matched = [field for field in candidates if _contains_phrase(field.text, constraint.name)]
    if not matched:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.NOT_EVIDENCED,
            evidence_text=None,
            observation="certification_not_evidenced",
        )
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=EvidenceStatus.SUPPORTED,
        evidence_text=_clip(matched[0].text),
        observation="certification_found",
    )


def _evaluate_language(
    constraint: LanguageProficiencyConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    matched = [field for field in fields if _contains_phrase(field.text, constraint.language)]
    if not matched:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.NOT_EVIDENCED,
            evidence_text=None,
            observation="language_not_evidenced",
        )
    if constraint.level is None:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.PARTIAL,
            evidence_text=_clip(matched[0].text),
            observation="language_level_unqualified",
        )
    levels = [
        match.group(0).casefold()
        for field in matched
        for match in _LEVEL_RE.finditer(field.text)
    ]
    expected = _LEVEL_RANK.get(constraint.level.casefold(), 0)
    actual = max((_LEVEL_RANK.get(level, 0) for level in levels), default=0)
    met = actual >= expected
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=EvidenceStatus.SUPPORTED if met else EvidenceStatus.PARTIAL,
        evidence_text=_clip(matched[0].text),
        observation="language_level_met" if met else "language_level_below",
    )


def _period_is_abbreviation(text: str, position: int) -> bool:
    before = text[max(0, position - 7) : position + 1].casefold()
    after = text[position + 1 : position + 5]
    if (
        position > 0
        and position + 1 < len(text)
        and text[position - 1].isdigit()
        and text[position + 1].isdigit()
    ):
        return True
    if re.search(r"\b(?:e|i|esp|etc|vs|fig|no|approx)\.$", before):
        return True
    if re.match(r"net\b|js\b|com\b|org\b", after, re.I) and (
        position == 0 or text[position - 1] in {" ", "/", "("}
    ):
        return True
    return bool(re.search(r"(?:\b[a-z]\.){2,}$", before))


def _context_around_match(text: str, start: int, end: int) -> str:
    boundaries = [index for index, char in enumerate(text) if char in "!?;\n"]
    boundaries.extend(
        index
        for index, char in enumerate(text)
        if char == "." and not _period_is_abbreviation(text, index)
    )
    left = max((position + 1 for position in boundaries if position < start), default=0)
    right = min((position for position in boundaries if position >= end), default=len(text))
    return text[left:right].strip()


def _matched_polarity(context: str, matched_text: str) -> tuple[bool, bool]:
    match = re.search(re.escape(matched_text), context, re.I)
    if not match:
        return False, False
    prefix = context[max(0, match.start() - 65) : match.start()]
    prefix = re.split(r"\b(?:but|however|whereas|yet)\b", prefix, flags=re.I)[-1]
    suffix = context[match.end() : match.end() + 65]
    negative_prefix = bool(
        _NEGATION_RE.search(re.sub(r"\bnot\s+only\b", "", prefix, flags=re.I))
    )
    negative_suffix = bool(
        re.match(
            r"\W*(?:(?:is|are|was|were|has\s+been|have\s+been)\s+)?"
            r"(?:not(?!\s+only\b)|never|without)\b",
            suffix,
            re.I,
        )
    )
    future_prefix = bool(_FUTURE_INTENT_RE.search(prefix))
    future_suffix = bool(
        re.match(
            r"\W*(?:(?:is|are|was|were)\s+)?(?:planned|scheduled|expected)\b",
            suffix,
            re.I,
        )
        or _FUTURE_COMPLETION_RE.search(suffix)
    )
    return negative_prefix or negative_suffix, future_prefix or future_suffix


def _evaluate_work_authorization(
    constraint: WorkAuthorizationConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    candidates = [field for field in fields if field.section_type == "profile"]
    matched_fields: list[CVTextField] = []
    scoped_fields: list[CVTextField] = []
    denied_fields: list[CVTextField] = []
    for field in candidates:
        for match in _WORK_AUTH_CUE_RE.finditer(field.text):
            context = _context_around_match(field.text, match.start(), match.end())
            if any(_matched_polarity(context, match.group(0))) or _WORK_AUTH_NEGATIVE_RE.search(
                context
            ):
                denied_fields.append(field)
                continue
            matched_fields.append(field)
            if not constraint.jurisdiction or _contains_phrase(context, constraint.jurisdiction):
                scoped_fields.append(field)
    if scoped_fields:
        status = EvidenceStatus.SUPPORTED
        observation = "authorization_confirmed"
    elif matched_fields:
        status = EvidenceStatus.PARTIAL
        observation = "authorization_unconfirmed"
    elif denied_fields:
        status = EvidenceStatus.CONFLICTING
        observation = "authorization_denied"
    else:
        status = EvidenceStatus.UNVERIFIABLE
        observation = "authorization_unconfirmed"

    if constraint.sponsorship_available is False and scoped_fields:
        sponsorship_free = [
            field for field in scoped_fields if _SPONSORSHIP_FREE_RE.search(field.text)
        ]
        requires_sponsor = [
            field
            for field in scoped_fields
            if _SPONSORSHIP_REQUIRED_RE.search(field.text)
            and field not in sponsorship_free
            and not _SPONSORSHIP_UNCERTAIN_RE.search(field.text)
        ]
        if requires_sponsor:
            status, observation = EvidenceStatus.CONFLICTING, "sponsorship_required_but_unavailable"
        elif not sponsorship_free:
            status, observation = EvidenceStatus.UNVERIFIABLE, "sponsorship_need_unconfirmed"

    evidence_field = next(
        iter(scoped_fields or matched_fields or denied_fields), None
    )
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=status,
        evidence_text=_clip(evidence_field.text) if evidence_field is not None else None,
        observation=observation,
    )


def _evaluate_geographic(
    constraint: GeographicEligibilityConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    candidates = [field for field in fields if field.section_type == "profile"]
    location_matches: list[CVTextField] = []
    covered_locations: set[str] = set()
    for field in candidates:
        if field.field_key != "location" and not _BASED_CUE_RE.search(field.text):
            continue
        for location in constraint.locations:
            match = re.search(re.escape(location), field.text, re.I)
            if not match or not _contains_phrase(field.text, location):
                continue
            context = _context_around_match(field.text, match.start(), match.end())
            relocation = re.search(r"\bopen\s+to\s+relocation\b", context, re.I)
            city = re.search(re.escape(location), context, re.I)
            if (
                any(_matched_polarity(context, location))
                or relocation
                and city
                and relocation.start() < city.start()
                or re.search(
                    r"\bnot\s+(?:currently\s+)?(?:based|located|living|resid\w*)\b",
                    context,
                    re.I,
                )
            ):
                continue
            location_matches.append(field)
            covered_locations.add(location)

    relocation_fields = [
        field for field in candidates if re.search(r"\bopen to relocation\b", field.text, re.I)
    ]

    if location_matches:
        missing = set(constraint.locations) - covered_locations
        if constraint.relation == "all" and missing:
            return ConstraintEvidence(
                constraint_id=constraint.id,
                status=EvidenceStatus.NOT_EVIDENCED,
                evidence_text=_clip(location_matches[0].text),
                observation="missing_required_location",
            )
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.SUPPORTED,
            evidence_text=_clip(location_matches[0].text),
            observation="location_confirmed",
        )
    if relocation_fields:
        return ConstraintEvidence(
            constraint_id=constraint.id,
            status=EvidenceStatus.PARTIAL,
            evidence_text=_clip(relocation_fields[0].text),
            observation="relocation_open",
        )
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=EvidenceStatus.UNVERIFIABLE,
        evidence_text=None,
        observation="location_unconfirmed",
    )


def _evaluate_numeric(
    constraint: NumericThresholdConstraint, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    outcome = evaluate_numeric_threshold(constraint, fields)
    return ConstraintEvidence(
        constraint_id=constraint.id,
        status=EvidenceStatus(outcome.status),
        evidence_text=_clip(outcome.evidence_text),
        observation=outcome.observation,
    )


def _evaluate_constraint(
    constraint: object, fields: Sequence[CVTextField]
) -> ConstraintEvidence:
    if isinstance(constraint, MinimumYearsConstraint):
        return _evaluate_minimum_years(constraint, fields)
    if isinstance(constraint, ExperienceDurationConstraint):
        return _evaluate_experience_duration(constraint, fields)
    if isinstance(constraint, DegreeConstraint):
        return _evaluate_degree(constraint, fields)
    if isinstance(constraint, CertificationConstraint):
        return _evaluate_certification(constraint, fields)
    if isinstance(constraint, LanguageProficiencyConstraint):
        return _evaluate_language(constraint, fields)
    if isinstance(constraint, WorkAuthorizationConstraint):
        return _evaluate_work_authorization(constraint, fields)
    if isinstance(constraint, GeographicEligibilityConstraint):
        return _evaluate_geographic(constraint, fields)
    if isinstance(constraint, NumericThresholdConstraint):
        return _evaluate_numeric(constraint, fields)
    constraint_id = str(getattr(constraint, "id", "unknown")) or "unknown"
    return ConstraintEvidence(
        constraint_id=constraint_id[:128],
        status=EvidenceStatus.UNVERIFIABLE,
        evidence_text=None,
        observation="unsupported_constraint_kind",
    )


def evaluate_leaf_constraints(
    leaf: RequirementLeaf, fields: Sequence[CVTextField]
) -> list[ConstraintEvidence]:
    """Return one deterministic verdict per constraint attached to ``leaf``."""

    results: list[ConstraintEvidence] = []
    for constraint in leaf.constraints:
        try:
            results.append(_evaluate_constraint(constraint, fields))
        except Exception:
            constraint_id = str(getattr(constraint, "id", "unknown")) or "unknown"
            results.append(
                ConstraintEvidence(
                    constraint_id=constraint_id[:128],
                    status=EvidenceStatus.UNVERIFIABLE,
                    evidence_text=None,
                    observation="evaluation_error",
                )
            )
    return results


class DeterministicConstraintEvaluator:
    """Callable adapter matching the scanner2 matcher's constraint seam."""

    def __call__(
        self, leaf: RequirementLeaf, fields: Sequence[CVTextField]
    ) -> list[ConstraintEvidence]:
        return evaluate_leaf_constraints(leaf, fields)


__all__ = ["DeterministicConstraintEvaluator", "evaluate_leaf_constraints"]
