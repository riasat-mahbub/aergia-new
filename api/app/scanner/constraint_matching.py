"""Reusable, source-grounded helpers for typed scanner constraints.

The matching module owns CV traversal and evidence locations.  This module
stays independent of it and accepts field-like objects with ``text``,
``section_type``, ``field_key`` and ``field_path`` attributes.  Outcomes use
plain status strings so the caller can adapt them to its public result model.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.scanner.requirements import (
    ExperienceDurationConstraint,
    NumericThresholdConstraint,
    WorkAuthorizationConstraint,
)


ConstraintStatus = Literal[
    "supported",
    "partial",
    "not_evidenced",
    "conflicting",
    "unverifiable",
]


class _FieldLike(Protocol):
    text: str
    section_type: str
    field_key: str
    field_path: str


@dataclass(frozen=True, slots=True)
class ConstraintOutcome:
    """Evidence-level result that the caller can convert to ConstraintEvidence."""

    status: ConstraintStatus
    evidence_text: str | None = None
    observation: str | None = None
    field_paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NumericThresholdMatch:
    constraint: NumericThresholdConstraint
    start: int
    end: int
    domain: str | None
    unit: str | None


@dataclass(frozen=True, slots=True)
class NumericThresholdScope:
    domain: str
    unit: str
    direction: Literal["upload", "download"] | None = None


_NUMBER = r"(?P<value>\d+(?:[.,]\d+)?)"
_UNIT = r"(?P<unit>Gbps|Gbit/s|Mbps|Mbit/s|Kbps|Kbit/s)\b"
_RANGE_RE = re.compile(
    rf"(?P<minimum>\d+(?:[.,]\d+)?)\s*(?:-|–|—|to|through)\s*"
    rf"(?P<maximum>\d+(?:[.,]\d+)?)\s*{_UNIT}",
    re.I,
)
_MEASURE_RE = re.compile(rf"{_NUMBER}\s*{_UNIT}", re.I)
_COMPARISON_RE = re.compile(
    r"(?P<operator>not\s+less\s+than|at\s+least|no\s+less\s+than|minimum(?:\s+of)?|at\s+a\s+minimum|>=|≥|"
    r"more\s+than|greater\s+than|over|>|at\s+most|no\s+more\s+than|maximum(?:\s+of)?|"
    r"up\s+to|<=|≤|less\s+than|below|under|<)\s*$",
    re.I,
)
_BANDWIDTH_DOMAIN_RE = re.compile(
    r"\b(?:wired\s+)?(?:internet|network|broadband|connection)\b|"
    r"\b(?:download|upload|bandwidth|throughput)\s+(?:speed|rate|capacity)?\b|"
    r"\b(?:speed|rate)\s+of\s+(?:the\s+)?(?:internet|network|connection)\b",
    re.I,
)
_BANDWIDTH_HOME_CONTEXT_RE = re.compile(
    r"\b(?:home|personal|residential)\s+(?:wired\s+)?(?:internet|broadband|network)\b|"
    r"\b(?:wired|home|personal|residential)\s+internet\b|"
    r"\b(?:internet|broadband)\s+(?:connection|service|speed|plan)\b|"
    r"\b(?:internet|broadband)\s+(?:connection|speed|service|plan)\s+at\s+home\b|"
    r"\b(?:internet|broadband)\b[^.;!?]{0,50}\bat\s+home\b|"
    r"\bat\s+home\b[^.;!?]{0,50}\b(?:internet|broadband)\b",
    re.I,
)
_BANDWIDTH_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|without|lacks?)\s+(?:a\s+)?(?:home|personal|residential|wired\s+)?"
    r"(?:internet|broadband|connection|speed|bandwidth)\b|"
    r"\b(?:internet|broadband|connection|speed|bandwidth)\b[^.;!?]{0,30}"
    r"\b(?:not\s+available|not\s+connected|without\s+(?:a\s+)?connection)\b|"
    r"\bnot\s+(?:currently\s+)?(?:wired|connected)\b",
    re.I,
)
_BANDWIDTH_FUTURE_RE = re.compile(
    r"\b(?:plan|intend|hope|expect|will)\s+(?:to\s+)?"
    r"(?:get|obtain|upgrade|install|switch|purchase|set\s+up|improve|have)\b|"
    r"\b(?:planning|intending|hoping|expecting)\s+to\s+"
    r"(?:get|obtain|upgrade|install|switch|purchase|set\s+up|improve|have)\b",
    re.I,
)
_MEASURE_SEPARATOR_RE = re.compile(r",\s*(?:(?:and|or)\s*)?|\s+(?:and|or)\s+", re.I)
_NOT_REQUIRED_RE = re.compile(
    r"\b(?:not\s+required|not\s+necessary|not\s+mandatory|not\s+needed|"
    r"no\s+need\s+to|need\s+not|optional(?:ly)?)\b",
    re.I,
)
_DURATION_SOURCE_ALIASES: dict[str, frozenset[str]] = {
    "internship": frozenset({"internship", "internships", "intern"}),
    "co-op placement": frozenset({"co-op placement", "co-op", "co op", "coop", "cooperative placement"}),
    "academic project": frozenset({"academic project", "course project", "school project", "university project", "college project"}),
    "personal project": frozenset({"personal project", "side project"}),
    "professional experience": frozenset({"professional experience", "work experience", "employment", "professional work", "paid work"}),
}
_SOURCE_PHRASE_RE = re.compile(
    r"\b(?:internships?|co[- ]?op(?:erative)?(?:\s+placements?)?|"
    r"academic\s+projects?|course\s+projects?|school\s+projects?|"
    r"university\s+projects?|college\s+projects?|personal\s+projects?|side\s+projects?|"
    r"professional\s+experience|work\s+experience|employment|paid\s+work)\b",
    re.I,
)
_WORK_AUTH_RE = re.compile(
    r"\b(?:authorized|authorised|eligible|have\s+the\s+right|right)\s+to\s+work\b|"
    r"\bwork\s+authorization\b|\bwork\s+permit\b|\bvisa\s+sponsorship\b",
    re.I,
)
_JURISDICTION_RE = re.compile(
    r"\b(?:to\s+work|work\s+authorization|work\s+permit|visa\s+sponsorship)\s+"
    r"(?:in|for)\s+(?P<jurisdiction>(?:the\s+)?(?:United\s+States|U\.S\.?|USA|Canada|United\s+Kingdom|U\.K\.?|Australia|New\s+Zealand|Ireland|Germany|France))\b",
    re.I,
)
_SPONSORSHIP_FALSE_RE = re.compile(
    r"\b(?:no|without|not\s+(?:provide|offer|available|provided|offered)|"
    r"do\s+not\s+(?:provide|offer)|does\s+not\s+(?:provide|offer)|"
    r"don't\s+(?:provide|offer)|doesn't\s+(?:provide|offer))\b"
    r"[^.;!?]{0,55}\b(?:visa\s+)?sponsorship\b|"
    r"\b(?:visa\s+)?sponsorship\b[^.;!?]{0,45}\b(?:unavailable|not\s+available|not\s+provided|not\s+offered)\b",
    re.I,
)
_SPONSORSHIP_TRUE_RE = re.compile(
    r"\b(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:available|provided|offered)\b|"
    r"\b(?:provide|offer)\s+(?:visa\s+)?sponsorship\b|"
    r"\b(?:sponsor|sponsors|sponsoring)\s+(?:work\s+)?visas?\b",
    re.I,
)


def _field_text(field: object) -> str:
    value = getattr(field, "text", "")
    return value if isinstance(value, str) else ""


def _field_path(field: object) -> str | None:
    value = getattr(field, "field_path", None)
    return value if isinstance(value, str) and value else None


def _number(value: str) -> float:
    return float(value.replace(",", "."))


def _threshold_operator(prefix: str) -> Literal["eq", "gt", "gte", "lt", "lte"] | None:
    match = _COMPARISON_RE.search(prefix)
    if match is None:
        return None
    phrase = re.sub(r"\s+", " ", match.group("operator").casefold())
    if phrase in {"at least", "no less than", "not less than", "minimum", "minimum of", "at a minimum", ">=", "≥"}:
        return "gte"
    if phrase in {"more than", "greater than", "over", ">"}:
        return "gt"
    if phrase in {"at most", "no more than", "maximum", "maximum of", "up to", "<=", "≤"}:
        return "lte"
    if phrase in {"less than", "below", "under", "<"}:
        return "lt"
    return None


def numeric_threshold_scope(source_text: str) -> NumericThresholdScope | None:
    """Return supported measurement domain/unit only when the clause states it.

    The existing constraint schema has no dimension columns, so callers use
    this source-backed hook to interpret units.  Unrecognized scopes remain
    unavailable instead of being guessed from a bare number.
    """

    if not _BANDWIDTH_DOMAIN_RE.search(source_text):
        return None
    units = list(_MEASURE_RE.finditer(source_text))
    if not units:
        return None
    if any(re.fullmatch(r"[GMK]Bps", item.group("unit")) for item in units):
        # Byte rates are a different dimension from bit rates. The supported
        # bandwidth vocabulary deliberately does not normalize ambiguous B.
        return None
    if len({item.group("unit").casefold() for item in units}) > 1:
        return None
    unit = units[-1].group("unit").casefold()
    normalized_unit = {
        "gbps": "gbps",
        "gbit/s": "gbps",
        "mbps": "mbps",
        "mbit/s": "mbps",
        "kbps": "kbps",
        "kbit/s": "kbps",
    }.get(unit)
    if not normalized_unit:
        return None
    directions = {match.group(0).casefold() for match in re.finditer(r"\b(?:upload|download)\b", source_text, re.I)}
    if len(directions) > 1:
        return None
    direction = next(iter(directions), None)
    return NumericThresholdScope(domain="network_bandwidth", unit=normalized_unit, direction=direction)


def _threshold_clause_bounds(source_text: str, start: int, end: int) -> tuple[int, int]:
    boundary_start = max(source_text.rfind(mark, 0, start) for mark in (";", "!", "?", ".")) + 1
    next_boundaries = [position for mark in (";", "!", "?") if (position := source_text.find(mark, end)) >= 0]
    boundary_end = min(next_boundaries, default=len(source_text))
    # A dot is a boundary except when it is part of an abbreviation or a decimal.
    period = source_text.find(".", end)
    if period >= 0 and (period + 1 == len(source_text) or source_text[period + 1].isspace()):
        boundary_end = min(boundary_end, period)
    return boundary_start, boundary_end


def _measurement_scope(
    source_text: str,
    start: int,
    end: int,
    measures: Sequence[re.Match[str]],
) -> tuple[int, int, str, int]:
    base_start, base_end = _threshold_clause_bounds(source_text, start, end)
    previous = next((item for item in reversed(measures) if item.end() <= start and item.start() >= base_start), None)
    following = next((item for item in measures if item.start() >= end and item.end() <= base_end), None)
    local_start = base_start
    local_end = base_end
    comparison_start = base_start
    if previous is not None:
        connectors = list(_MEASURE_SEPARATOR_RE.finditer(source_text[previous.end() : start]))
        if connectors:
            comparison_start = previous.end() + connectors[-1].end()
            local_start = comparison_start
    if following is not None:
        connectors = list(_MEASURE_SEPARATOR_RE.finditer(source_text[end : following.start()]))
        if connectors:
            local_end = end + connectors[0].start()
    local_text = source_text[local_start:local_end].strip(" ,;:")

    # A later measure may follow "and" without repeating "internet". Carry
    # only the explicitly stated domain label forward, not another metric or
    # direction from the preceding threshold.
    if not _BANDWIDTH_DOMAIN_RE.search(local_text):
        prefix = source_text[base_start : previous.start() if previous is not None else start]
        domain = _BANDWIDTH_DOMAIN_RE.search(prefix)
        if domain is not None:
            local_text = f"{domain.group(0)} {local_text}".strip()
            local_start = base_start + domain.start()
    return local_start, local_end, local_text, comparison_start


def parse_numeric_thresholds(source_text: str, constraint_id_prefix: str) -> list[NumericThresholdMatch]:
    """Parse explicit bandwidth thresholds without assigning a unit by inference."""

    matches: list[NumericThresholdMatch] = []
    measures = list(_MEASURE_RE.finditer(source_text))
    for range_match in _RANGE_RE.finditer(source_text):
        clause_start, clause_end, clause, _comparison_start = _measurement_scope(
            source_text, range_match.start(), range_match.end(), measures,
        )
        scope = numeric_threshold_scope(clause)
        if scope is None or _NOT_REQUIRED_RE.search(clause):
            continue
        minimum = _number(range_match.group("minimum"))
        maximum = _number(range_match.group("maximum"))
        if minimum > maximum:
            continue
        matches.append(
            NumericThresholdMatch(
                constraint=NumericThresholdConstraint(
                    id=f"{constraint_id_prefix}-threshold-{range_match.start()}",
                    kind="numeric_threshold",
                    operator="range",
                    minimum=minimum,
                    maximum=maximum,
                    source_text=clause[:2_000],
                    confidence=0.90,
                ),
                start=clause_start,
                end=clause_end,
                domain=scope.domain,
                unit=scope.unit,
            )
        )

    range_spans = [(item.start, item.end) for item in matches]
    for measure in _MEASURE_RE.finditer(source_text):
        if any(start <= measure.start() < end for start, end in range_spans):
            continue
        clause_start, clause_end, clause, comparison_start = _measurement_scope(
            source_text, measure.start(), measure.end(), measures,
        )
        scope = numeric_threshold_scope(clause)
        if scope is None or _NOT_REQUIRED_RE.search(clause):
            continue
        operator = _threshold_operator(source_text[max(comparison_start, measure.start() - 70) : measure.start()])
        if operator is None:
            # Do not turn an unqualified measurement into a minimum or maximum.
            continue
        matches.append(
            NumericThresholdMatch(
                constraint=NumericThresholdConstraint(
                    id=f"{constraint_id_prefix}-threshold-{measure.start()}",
                    kind="numeric_threshold",
                    operator=operator,
                    value=_number(measure.group("value")),
                    source_text=clause[:2_000],
                    confidence=0.90,
                ),
                start=clause_start,
                end=clause_end,
                domain=scope.domain,
                unit=scope.unit,
            )
        )
    return sorted(matches, key=lambda item: (item.start, item.end))


def _to_mbps(value: float, unit: str) -> float:
    return value * {"kbps": 0.001, "mbps": 1.0, "gbps": 1_000.0}[unit]


def _numeric_observations(text: str) -> list[tuple[float, str, str | None]]:
    observations: list[tuple[float, str, str | None]] = []
    measures = list(_MEASURE_RE.finditer(text))
    for match in measures:
        unit = match.group("unit").casefold()
        normalized_unit = {
            "gbps": "gbps",
            "gbit/s": "gbps",
            "mbps": "mbps",
            "mbit/s": "mbps",
            "kbps": "kbps",
            "kbit/s": "kbps",
        }.get(unit)
        if normalized_unit is not None:
            _start, _end, clause, _comparison_start = _measurement_scope(text, match.start(), match.end(), measures)
            scope = numeric_threshold_scope(clause)
            if scope is None:
                continue
            observations.append(
                (
                    _to_mbps(_number(match.group("value")), normalized_unit),
                    match.group(0),
                    scope.direction,
                )
            )
    return observations


def evaluate_numeric_threshold(
    constraint: NumericThresholdConstraint,
    fields: Sequence[_FieldLike],
) -> ConstraintOutcome:
    """Compare an explicit internet/network bandwidth fact to a typed threshold."""

    scope = numeric_threshold_scope(constraint.source_text)
    if scope is None or scope.domain != "network_bandwidth":
        return ConstraintOutcome("unverifiable", observation="unsupported_numeric_scope")

    requirement_value = (
        _to_mbps(constraint.value, scope.unit)
        if constraint.value is not None
        else None
    )
    minimum = _to_mbps(constraint.minimum, scope.unit) if constraint.minimum is not None else None
    maximum = _to_mbps(constraint.maximum, scope.unit) if constraint.maximum is not None else None
    observations: list[tuple[_FieldLike, float, str, str | None]] = []
    wrong_direction = False
    for field in fields:
        text = _field_text(field)
        section_type = str(getattr(field, "section_type", "")).casefold()
        field_path = str(getattr(field, "field_path", "")).casefold()
        # A candidate's internet speed belongs in profile data and must name a
        # home/personal/wired internet connection. A project benchmark,
        # employer network, course note or generic Mbps value cannot prove it.
        if section_type not in {"profile", "personal", "personal_information"} and not field_path.startswith("profile."):
            continue
        if not _BANDWIDTH_HOME_CONTEXT_RE.search(text):
            continue
        if _BANDWIDTH_NEGATION_RE.search(text) or _BANDWIDTH_FUTURE_RE.search(text):
            continue
        if re.search(
            r"\b(?:not|never|cannot|can['’]t|couldn['’]t|don['’]t|doesn['’]t|didn['’]t)\b|"
            r"\b(?:up\s+to|at\s+most|less\s+than|at\s+least|more\s+than|advertised|"
            r"course|curriculum|employer|company\s+network|job\s+posting|requires?)\b",
            text, re.I,
        ):
            continue
        field_observations = _numeric_observations(text)
        direction_matches = [
            (value, raw, direction)
            for value, raw, direction in field_observations
            if scope.direction is None or direction == scope.direction
        ]
        if not direction_matches:
            if any(direction for _value, _raw, direction in field_observations):
                wrong_direction = True
            continue
        observations.extend(
            (field, value, raw, direction)
            for value, raw, direction in direction_matches
        )
    if not observations:
        return ConstraintOutcome(
            "unverifiable",
            observation="required_direction_not_documented" if wrong_direction else "bandwidth_not_documented",
        )

    distinct_values = {
        (value, direction)
        for _field, value, _raw, direction in observations
    }
    if len(distinct_values) > 1:
        return ConstraintOutcome(
            "unverifiable",
            evidence_text=", ".join(dict.fromkeys(raw for _field, _value, raw, _direction in observations))[:2_000],
            observation="contradictory_bandwidth_observations",
            field_paths=tuple(dict.fromkeys(path for field, _value, _raw, _direction in observations if (path := _field_path(field)))),
        )

    def meets(value: float) -> bool:
        if constraint.operator == "eq":
            return requirement_value is not None and value == requirement_value
        if constraint.operator == "gt":
            return requirement_value is not None and value > requirement_value
        if constraint.operator == "gte":
            return requirement_value is not None and value >= requirement_value
        if constraint.operator == "lt":
            return requirement_value is not None and value < requirement_value
        if constraint.operator == "lte":
            return requirement_value is not None and value <= requirement_value
        return (minimum is None or value >= minimum) and (maximum is None or value <= maximum)

    all_meet = all(meets(value) for _field, value, _raw, _direction in observations)
    if all_meet:
        return ConstraintOutcome(
            "supported",
            evidence_text=", ".join(dict.fromkeys(raw for _field, _value, raw, _direction in observations))[:2_000],
            observation="explicit_bandwidth_meets_threshold",
            field_paths=tuple(dict.fromkeys(path for field, _value, _raw, _direction in observations if (path := _field_path(field)))),
        )
    return ConstraintOutcome(
        "conflicting",
        evidence_text=", ".join(dict.fromkeys(raw for _field, _value, raw, _direction in observations))[:2_000],
        observation="explicit_bandwidth_below_threshold",
        field_paths=tuple(dict.fromkeys(path for field, _value, _raw, _direction in observations if (path := _field_path(field)))),
    )


def _normalize_source(value: str) -> str:
    return " ".join(value.casefold().replace("–", "-").replace("—", "-").split())


def _classify_duration_sources(fields: Sequence[_FieldLike]) -> set[str]:
    text = " ".join(
        [
            *(_field_text(field) for field in fields),
            *(str(getattr(field, "section_type", "")) for field in fields),
            *(str(getattr(field, "field_key", "")) for field in fields),
        ]
    )
    normalized = _normalize_source(text)
    found: set[str] = set()
    for category, aliases in _DURATION_SOURCE_ALIASES.items():
        if any(re.search(rf"(?<!\w){re.escape(alias)}s?(?!\w)", normalized) for alias in aliases):
            found.add(category)
    if any(
        str(getattr(field, "section_type", "")).casefold() == "experience"
        for field in fields
    ):
        found.add("professional experience")
    return found


def duration_source_is_allowed(
    constraint: ExperienceDurationConstraint,
    fields: Sequence[_FieldLike],
) -> bool:
    """Return whether one CV entry is an explicitly permitted duration source.

    Empty allowed-source metadata preserves the previous all-experience
    behavior. Academic/personal projects require their own stated label; a
    generic projects section is not enough to infer that status.
    """

    if not constraint.allowed_evidence_sources:
        return True
    allowed: set[str] = set()
    for item in constraint.allowed_evidence_sources:
        normalized = _normalize_source(item)
        for category, aliases in _DURATION_SOURCE_ALIASES.items():
            if normalized in aliases or normalized == category:
                allowed.add(category)
    return bool(allowed.intersection(_classify_duration_sources(fields)))


def parse_duration_allowed_sources(source_text: str) -> list[str]:
    """Read stated experience-source qualifiers without widening their scope."""

    result: list[str] = []
    for match in _SOURCE_PHRASE_RE.finditer(source_text):
        phrase = _normalize_source(match.group(0))
        phrase = re.sub(r"\b(internship|placement|project)s\b", r"\1", phrase)
        category = next(
            (
                name
                for name, aliases in _DURATION_SOURCE_ALIASES.items()
                if phrase == name or phrase in aliases
            ),
            None,
        )
        if category is not None and category not in result:
            result.append(category)
    if (
        result
        and "professional experience" not in result
        and re.search(r"\bincluding\b", source_text, re.I)
        and not re.search(r"\b(?:only|exclusively|limited\s+to|restricted\s+to)\b", source_text, re.I)
    ):
        # "Including" makes the following examples additive; it does not
        # silently exclude the ordinary employment evidence that precedes it.
        result.append("professional experience")
    return result


def parse_work_authorization(
    source_text: str,
    constraint_id: str,
) -> WorkAuthorizationConstraint | None:
    """Extract only explicitly stated jurisdiction/sponsorship facts."""

    cue = _WORK_AUTH_RE.search(source_text)
    if cue is None:
        return None
    jurisdiction_match = _JURISDICTION_RE.search(source_text)
    jurisdiction = jurisdiction_match.group("jurisdiction").strip() if jurisdiction_match else None
    if jurisdiction:
        jurisdiction = re.sub(r"\b(?:U\.S\.?|USA)\b", "United States", jurisdiction, flags=re.I)
        jurisdiction = re.sub(r"\bU\.K\.?\b", "United Kingdom", jurisdiction, flags=re.I)

    sponsorship_available: bool | None = None
    if _SPONSORSHIP_FALSE_RE.search(source_text):
        sponsorship_available = False
    elif _SPONSORSHIP_TRUE_RE.search(source_text):
        sponsorship_available = True
    return WorkAuthorizationConstraint(
        id=constraint_id,
        kind="work_authorization",
        jurisdiction=jurisdiction,
        sponsorship_available=sponsorship_available,
        source_text=source_text[:2_000],
        confidence=0.90,
    )


__all__ = [
    "ConstraintOutcome",
    "NumericThresholdMatch",
    "NumericThresholdScope",
    "duration_source_is_allowed",
    "evaluate_numeric_threshold",
    "numeric_threshold_scope",
    "parse_duration_allowed_sources",
    "parse_numeric_thresholds",
    "parse_work_authorization",
]
