"""Synthetic evidence-matching benchmark for scanner assessors.

The corpus deliberately contains no candidate identity or copied CV/JD text.
Assessors receive one :class:`BenchmarkCase` and return criterion-level
judgments through the small ``assess(case)`` contract documented below.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
import statistics
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any


EVIDENCE_STATUSES = (
    "supported",
    "partial",
    "not_evidenced",
    "conflicting",
    "unverifiable",
)
PREDICTION_STATUSES = (*EVIDENCE_STATUSES, "missing")
DEFAULT_CORPUS = Path(__file__).parents[2] / "tests" / "fixtures" / "scanner" / "semantic-evidence" / "cases.json"
_TOKEN_RE = re.compile(r"[a-z0-9+#./-]+", re.I)
_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
        "candidate", "could", "demonstrated", "do", "does", "for", "from", "has", "have",
        "in", "is", "it", "of", "on", "or", "should", "the", "their", "this", "to",
        "was", "were", "will", "with", "would", "work", "working", "experience",
    }
)


@dataclass(frozen=True, slots=True)
class EvidenceAnchor:
    """Manually reviewed CV evidence associated with a criterion."""

    entry_id: str
    field_path: str
    quote: str


@dataclass(frozen=True, slots=True)
class BenchmarkCriterion:
    id: str
    source_text: str
    hypothesis: str
    expected_status: str
    reference_evidence: tuple[EvidenceAnchor, ...]


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    id: str
    sector: str
    split: str
    job_text: str
    cv: Mapping[str, Any]
    criteria: tuple[BenchmarkCriterion, ...]
    scanner_concepts: Mapping[str, str]
    excluded_job_text: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible view for plugins that prefer plain data."""

        return {
            "id": self.id,
            "sector": self.sector,
            "split": self.split,
            "job_text": self.job_text,
            "cv": dict(self.cv),
            "criteria": [
                {
                    "id": criterion.id,
                    "source_text": criterion.source_text,
                    "hypothesis": criterion.hypothesis,
                    "scanner_concept": self.scanner_concepts.get(criterion.id, ""),
                }
                for criterion in self.criteria
            ],
            "excluded_job_text": list(self.excluded_job_text),
        }


@dataclass(frozen=True, slots=True)
class Citation:
    entry_id: str
    field_path: str
    quote: str


@dataclass(frozen=True, slots=True)
class CriterionJudgment:
    status: str
    evidence: tuple[Citation, ...] = ()


@dataclass(frozen=True, slots=True)
class AssessorOutput:
    """Expected assessor return value: ``{criterion_id: judgment}``.

    A plain mapping with a ``judgments`` object is accepted as well. Each
    judgment has a status and optional evidence records with ``entry_id``,
    ``field_path``, and an exact source ``quote`` (``excerpt`` is an alias).
    """

    judgments: Mapping[str, CriterionJudgment]


Assessor = Callable[[BenchmarkCase], AssessorOutput | Mapping[str, Any] | Any]


def _path_value(value: object, path: str) -> object | None:
    """Resolve the scanner's bracket-style CV field paths."""

    current = value
    for part in re.findall(r"(?:^|\.)([^.\[]+)|\[([^\]]+)\]", path):
        key = part[0] or part[1]
        if key.isdigit():
            if not isinstance(current, Sequence) or isinstance(current, (str, bytes)):
                return None
            index = int(key)
            if index >= len(current):
                return None
            current = current[index]
        else:
            if isinstance(current, Mapping):
                current = current.get(key)
            else:
                return None
    return current


def _cv_fields(cv: Mapping[str, Any]) -> list[dict[str, str]]:
    """Flatten textual fields using the scanner's current path convention."""

    fields: list[dict[str, str]] = []
    sections = cv.get("sections")
    if not isinstance(sections, Sequence) or isinstance(sections, (str, bytes)):
        return fields
    for section_index, section in enumerate(sections):
        if not isinstance(section, Mapping) or section.get("enabled") is False:
            continue
        collection_name = "data" if "data" in section else "entries"
        collection = section.get(collection_name)
        if isinstance(collection, Sequence) and not isinstance(collection, (str, bytes)):
            records = list(enumerate(collection))
        elif isinstance(collection, Mapping):
            records = [(None, collection)]
        else:
            continue
        for record_index, record in records:
            if not isinstance(record, Mapping):
                continue
            raw_entry_id = record.get("id")
            if raw_entry_id is None:
                continue
            entry_id = str(raw_entry_id)
            for key, raw_text in record.items():
                if key == "id" or not isinstance(raw_text, str) or not raw_text.strip():
                    continue
                if record_index is None:
                    field_path = f"sections[{section_index}].{collection_name}[{key}]"
                else:
                    field_path = f"sections[{section_index}].{collection_name}[{record_index}][{key}]"
                fields.append(
                    {
                        "entry_id": entry_id,
                        "field_path": field_path,
                        "text": raw_text,
                    }
                )
    return fields


def _anchor_from_mapping(value: Mapping[str, Any]) -> EvidenceAnchor:
    return EvidenceAnchor(
        entry_id=str(value.get("entry_id", "")),
        field_path=str(value.get("field_path", "")),
        quote=str(value.get("quote", value.get("excerpt", ""))),
    )


def _validate_case(case: BenchmarkCase) -> None:
    if not case.id or not case.sector or not case.split or not case.job_text.strip():
        raise ValueError("benchmark case requires id, sector, split, and nonblank job_text")
    fields_by_path = {field["field_path"]: field for field in _cv_fields(case.cv)}
    criteria_ids: set[str] = set()
    for criterion in case.criteria:
        if not criterion.id or criterion.id in criteria_ids:
            raise ValueError(f"case {case.id} has a blank or duplicate criterion id")
        criteria_ids.add(criterion.id)
        if criterion.expected_status not in EVIDENCE_STATUSES:
            raise ValueError(f"case {case.id} has unknown expected status {criterion.expected_status!r}")
        if not criterion.source_text.strip() or criterion.source_text not in case.job_text:
            raise ValueError(f"case {case.id}/{criterion.id} source_text is not present in job_text")
        if not case.scanner_concepts.get(criterion.id, "").strip():
            raise ValueError(f"case {case.id}/{criterion.id} lacks a manual scanner concept")
        for anchor in criterion.reference_evidence:
            field = fields_by_path.get(anchor.field_path)
            if (
                field is None
                or field["entry_id"] != anchor.entry_id
                or not anchor.quote
                or anchor.quote not in field["text"]
            ):
                raise ValueError(f"case {case.id}/{criterion.id} has invalid reference evidence provenance")
    for excluded in case.excluded_job_text:
        if not excluded.strip() or excluded not in case.job_text:
            raise ValueError(f"case {case.id} has excluded text absent from job_text")


def load_cases(source: Path | Sequence[Mapping[str, Any]] | None = None) -> list[BenchmarkCase]:
    """Load and validate the synthetic corpus."""

    if source is None:
        raw_cases = json.loads(DEFAULT_CORPUS.read_text(encoding="utf-8"))
    elif isinstance(source, Path):
        raw_cases = json.loads(source.read_text(encoding="utf-8"))
    else:
        raw_cases = list(source)
    if not isinstance(raw_cases, list):
        raise ValueError("benchmark corpus must be a JSON array")

    cases: list[BenchmarkCase] = []
    seen_case_ids: set[str] = set()
    for raw in raw_cases:
        if not isinstance(raw, Mapping):
            raise ValueError("benchmark case must be an object")
        criteria = tuple(
            BenchmarkCriterion(
                id=str(item["id"]),
                source_text=str(item["source_text"]),
                hypothesis=str(item["hypothesis"]),
                expected_status=str(item["expected_status"]),
                reference_evidence=tuple(
                    _anchor_from_mapping(anchor)
                    for anchor in item.get("reference_evidence", [])
                ),
            )
            for item in raw.get("criteria", [])
        )
        case = BenchmarkCase(
            id=str(raw["id"]),
            sector=str(raw["sector"]),
            split=str(raw.get("split", "development")),
            job_text=str(raw["job_text"]),
            cv=raw["cv"],
            criteria=criteria,
            scanner_concepts={str(key): str(value) for key, value in raw.get("scanner_concepts", {}).items()},
            excluded_job_text=tuple(str(value) for value in raw.get("excluded_job_text", [])),
        )
        if case.id in seen_case_ids:
            raise ValueError(f"duplicate benchmark case id {case.id!r}")
        seen_case_ids.add(case.id)
        _validate_case(case)
        cases.append(case)
    return cases


def _to_plain(value: object) -> object:
    if hasattr(value, "model_dump"):
        return value.model_dump()  # type: ignore[no-any-return]
    if hasattr(value, "value") and not isinstance(value, str):
        return value.value  # type: ignore[no-any-return]
    return value


def _get(value: object, key: str, default: object = None) -> object:
    value = _to_plain(value)
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _normalize_judgment(value: object) -> CriterionJudgment:
    status_value = _get(value, "status")
    status_value = _to_plain(status_value)
    status = str(status_value) if status_value is not None else ""
    raw_evidence = _get(value, "evidence", _get(value, "locations", [])) or []
    if isinstance(raw_evidence, (str, bytes, Mapping)):
        raw_evidence = [raw_evidence]
    citations: list[Citation] = []
    for item in raw_evidence:
        if isinstance(item, (str, bytes)):
            citations.append(Citation("", "", str(item)))
        else:
            citations.append(
                Citation(
                    entry_id=str(_get(item, "entry_id", "") or ""),
                    field_path=str(_get(item, "field_path", "") or ""),
                    quote=str(
                        _get(item, "quote", _get(item, "excerpt", _get(item, "matched_text", "")))
                        or ""
                    ),
                )
            )
    if status not in EVIDENCE_STATUSES:
        raise ValueError(f"assessor returned unknown evidence status {status!r}")
    return CriterionJudgment(status=status, evidence=tuple(citations))


def normalize_assessment(raw: object) -> dict[str, CriterionJudgment]:
    """Normalize plugin output into criterion-id keyed judgments."""

    raw = _to_plain(raw)
    if isinstance(raw, AssessorOutput):
        raw = raw.judgments
    values = _get(raw, "judgments", _get(raw, "criteria", raw))
    if isinstance(values, Mapping):
        judgments: dict[str, CriterionJudgment] = {}
        for criterion_id, value in values.items():
            # Ignore metadata fields in a directly returned serialized report.
            if str(criterion_id) in {"status", "evidence", "summary"}:
                continue
            judgments[str(criterion_id)] = _normalize_judgment(value)
        return judgments
    if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
        judgments = {}
        for value in values:
            criterion_id = _get(value, "criterion_id", _get(value, "requirement_id", _get(value, "id")))
            if criterion_id is None:
                raise ValueError("assessor list judgments require criterion_id, requirement_id, or id")
            judgments[str(criterion_id)] = _normalize_judgment(value)
        return judgments
    raise ValueError("assessor must return criterion-id keyed judgments")


def _tokens(text: str) -> set[str]:
    return {
        token.casefold().strip("./-")
        for token in _TOKEN_RE.findall(text)
        if token.casefold() not in _STOP_WORDS and len(token) > 1
    }


def lexical_overlap_assessor(case: BenchmarkCase) -> AssessorOutput:
    """A token-overlap comparison baseline, with no access to gold labels.

    The baseline scores each hypothesis against one CV field at a time. It is
    intentionally literal: it does not resolve negation, future intent,
    qualifications, compound-duty scope, or missing-data uncertainty. Its
    errors make a useful comparison point for semantic assessors.
    """

    fields = _cv_fields(case.cv)
    judgments: dict[str, CriterionJudgment] = {}
    for criterion in case.criteria:
        query = _tokens(criterion.hypothesis)
        best: tuple[float, dict[str, str], set[str]] | None = None
        if query:
            for field in fields:
                hits = query & _tokens(field["text"])
                score = len(hits) / len(query)
                if best is None or score > best[0]:
                    best = (score, field, hits)
        if best is None or best[0] < 0.25:
            judgments[criterion.id] = CriterionJudgment("not_evidenced")
            continue
        score, field, _hits = best
        status = "supported" if score >= 0.65 else "partial"
        judgments[criterion.id] = CriterionJudgment(
            status,
            evidence=(Citation(field["entry_id"], field["field_path"], field["text"]),),
        )
    return AssessorOutput(judgments)


def existing_scanner_assessor(case: BenchmarkCase) -> AssessorOutput:
    """Run the production normalizer and matcher without learned model spans.

    Full source clauses pass through the normalizer, preserving obligations,
    qualifiers and ALL/ANY structure. This is a reproducible rule-path baseline,
    not a benchmark of the GLiNER span model or the complete extraction pipeline.
    """
    from app.scanner.extraction import extract_requirements_from_entities
    from app.scanner.matching import evaluate_semantic_coverage

    judgments: dict[str, CriterionJudgment] = {}
    for criterion in case.criteria:
        extraction = extract_requirements_from_entities(
            f"Required Qualifications\n{criterion.source_text}", {},
        )
        if not extraction.requirements:
            judgments[criterion.id] = CriterionJudgment("unverifiable")
            continue
        analysis = evaluate_semantic_coverage(extraction.requirements, case.cv)
        states = {str(item.status) for item in analysis.requirements}
        if states == {"supported"}:
            status = "supported"
        elif "conflicting" in states:
            status = "conflicting"
        elif states.intersection({"supported", "partial"}):
            status = "partial"
        elif "unverifiable" in states:
            status = "unverifiable"
        else:
            status = "not_evidenced"
        citations = tuple(dict.fromkeys(
            Citation(location.entry_id or "", location.field_path, location.excerpt)
            for evidence in analysis.evidence for location in evidence.locations
        ))
        judgments[criterion.id] = CriterionJudgment(status, citations)
    return AssessorOutput(judgments)


def judge_assessor(judge: Any, *, max_seconds_per_case: float = 15.0) -> Assessor:
    """Adapt a local premise/hypothesis judge over isolated CV fields.

    A field is assessed independently, which prevents evidence from separate
    entries from being combined into one citation. The time budget stops new
    calls between judgments; a single model call is bounded by the judge's own
    timeout or local runtime.
    """

    if max_seconds_per_case <= 0:
        raise ValueError("max_seconds_per_case must be positive")

    def assess(case: BenchmarkCase) -> AssessorOutput:
        started = perf_counter()
        fields = _cv_fields(case.cv)
        judgments: dict[str, CriterionJudgment] = {}
        unavailable = False
        for criterion in case.criteria:
            observed: list[tuple[str, Citation | None]] = []
            if unavailable:
                judgments[criterion.id] = CriterionJudgment("unverifiable")
                continue
            for field in fields:
                if perf_counter() - started >= max_seconds_per_case:
                    observed.append(("unverifiable", None))
                    break
                try:
                    result = judge.assess(field["text"], criterion.hypothesis)
                except Exception as exc:  # noqa: BLE001 - unavailable local model abstains
                    if type(exc).__name__ == "ModelUnavailable":
                        unavailable = True
                        observed.append(("unverifiable", None))
                        break
                    raise
                status_value = _to_plain(_get(result, "status", "unverifiable"))
                status = str(status_value)
                if status not in EVIDENCE_STATUSES:
                    status = "unverifiable"
                quote = _get(result, "quote")
                if status in {"supported", "partial", "conflicting"}:
                    if not isinstance(quote, str) or not quote.strip() or quote not in field["text"]:
                        observed.append(("unverifiable", None))
                        continue
                    observed.append(
                        (status, Citation(field["entry_id"], field["field_path"], quote))
                    )
                else:
                    observed.append((status, None))
            states = {status for status, _citation in observed}
            if "supported" in states and "conflicting" in states:
                final_status = "unverifiable"
            elif "supported" in states:
                final_status = "supported"
            elif "partial" in states:
                final_status = "partial"
            elif "conflicting" in states:
                final_status = "conflicting"
            elif states == {"not_evidenced"}:
                final_status = "not_evidenced"
            else:
                final_status = "unverifiable"
            citations = tuple(
                citation
                for status, citation in observed
                if citation is not None and status in {"supported", "partial", "conflicting"}
            )
            judgments[criterion.id] = CriterionJudgment(final_status, citations)
        return AssessorOutput(judgments)

    return assess


def load_assessor(specification: str) -> Assessor:
    """Load a plugin in ``package.module:callable`` form."""

    if ":" not in specification:
        raise ValueError("assessor must use the form package.module:callable")
    module_name, attribute = specification.split(":", 1)
    if not module_name or not attribute:
        raise ValueError("assessor must use the form package.module:callable")
    assessor = getattr(importlib.import_module(module_name), attribute)
    if not callable(assessor):
        raise TypeError(f"assessor {specification!r} is not callable")
    return assessor


def _provenance(case: BenchmarkCase, citation: Citation, fields_by_path: Mapping[str, dict[str, str]]) -> bool:
    field = fields_by_path.get(citation.field_path)
    return bool(
        field
        and citation.entry_id
        and citation.entry_id == field["entry_id"]
        and citation.quote
        and citation.quote in field["text"]
    )


def _reference_match(criterion: BenchmarkCriterion, citation: Citation) -> bool:
    return any(
        citation.entry_id == anchor.entry_id
        and citation.field_path == anchor.field_path
        and (anchor.quote in citation.quote or citation.quote in anchor.quote)
        for anchor in criterion.reference_evidence
    )


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def _metrics(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    matrix = {status: {predicted: 0 for predicted in PREDICTION_STATUSES} for status in EVIDENCE_STATUSES}
    expected_counts: Counter[str] = Counter()
    predicted_counts: Counter[str] = Counter()
    exact = 0
    returned = 0
    criterion_count = len(records)
    false_supported = 0
    false_supported_by_expected: Counter[str] = Counter()
    citation_count = 0
    valid_citations = 0
    reference_citation_count = 0
    matching_reference_citations = 0
    supported_without_citation = 0
    for record in records:
        expected = str(record["expected_status"])
        predicted = str(record["predicted_status"] or "missing")
        expected_counts[expected] += 1
        predicted_counts[predicted] += 1
        matrix[expected][predicted] += 1
        if predicted != "missing":
            returned += 1
            exact += predicted == expected
        if predicted == "supported" and expected != "supported":
            false_supported += 1
            false_supported_by_expected[expected] += 1
        citations = record["citations"]
        citation_count += len(citations)
        valid_citations += sum(bool(citation["valid_provenance"]) for citation in citations)
        if record["reference_evidence_count"]:
            reference_citation_count += len(citations)
            matching_reference_citations += sum(bool(citation["matches_reference"]) for citation in citations)
        if predicted == "supported" and not citations:
            supported_without_citation += 1
    true_supported = matrix["supported"]["supported"]
    predicted_supported = predicted_counts["supported"]
    decision_covered = sum(
        predicted_counts[status] for status in ("supported", "partial", "not_evidenced", "conflicting")
    )
    return {
        "criterion_count": criterion_count,
        "exact_matches": exact,
        "exact_accuracy": exact / criterion_count if criterion_count else None,
        "assessment_coverage": returned / criterion_count if criterion_count else None,
        "decision_coverage": decision_covered / criterion_count if criterion_count else None,
        "abstentions": predicted_counts["unverifiable"],
        "abstention_rate": predicted_counts["unverifiable"] / criterion_count if criterion_count else None,
        "missing_judgments": predicted_counts["missing"],
        "false_supported_count": false_supported,
        "false_supported_rate": false_supported / criterion_count if criterion_count else None,
        "false_supported_by_expected_status": {
            status: false_supported_by_expected[status]
            for status in EVIDENCE_STATUSES
            if status != "supported"
        },
        "supported_precision": true_supported / predicted_supported if predicted_supported else None,
        "supported_true_positives": true_supported,
        "supported_predictions": predicted_supported,
        "confusion_matrix": matrix,
        "provenance": {
            "citation_count": citation_count,
            "valid_citations": valid_citations,
            "invalid_citations": citation_count - valid_citations,
            "validity_rate": valid_citations / citation_count if citation_count else None,
            "supported_without_citation": supported_without_citation,
            "reference_citation_count": reference_citation_count,
            "matching_reference_citations": matching_reference_citations,
            "reference_match_rate": (
                matching_reference_citations / reference_citation_count
                if reference_citation_count
                else None
            ),
        },
    }


def run_benchmark(
    cases: Iterable[BenchmarkCase],
    assessor: Assessor,
    *,
    assessor_name: str = "custom",
) -> dict[str, Any]:
    """Evaluate an ``assess(case)`` callable and return metrics without source text."""

    case_list = list(cases)
    criterion_records: list[dict[str, Any]] = []
    case_results: list[dict[str, Any]] = []
    durations: list[float] = []
    for case in case_list:
        started = perf_counter()
        error_type: str | None = None
        try:
            judgments = normalize_assessment(assessor(case))
        except Exception as exc:  # noqa: BLE001 - retain per-case benchmark failures
            judgments = {}
            error_type = type(exc).__name__
        duration_ms = (perf_counter() - started) * 1_000
        durations.append(duration_ms)
        fields_by_path = {field["field_path"]: field for field in _cv_fields(case.cv)}
        criterion_results: list[dict[str, Any]] = []
        criterion_ids = {criterion.id for criterion in case.criteria}
        extraneous = sorted(set(judgments) - criterion_ids)
        for criterion in case.criteria:
            judgment = judgments.get(criterion.id)
            citations = []
            if judgment is not None:
                for citation in judgment.evidence:
                    citations.append(
                        {
                            "valid_provenance": _provenance(case, citation, fields_by_path),
                            "matches_reference": _reference_match(criterion, citation),
                        }
                    )
            record = {
                "case_id": case.id,
                "sector": case.sector,
                "split": case.split,
                "criterion_id": criterion.id,
                "expected_status": criterion.expected_status,
                "predicted_status": judgment.status if judgment is not None else None,
                "citations": citations,
                "reference_evidence_count": len(criterion.reference_evidence),
            }
            criterion_records.append(record)
            criterion_results.append(
                {
                    "criterion_id": criterion.id,
                    "expected_status": criterion.expected_status,
                    "predicted_status": record["predicted_status"],
                    "exact_match": record["predicted_status"] == criterion.expected_status,
                    "citation_count": len(citations),
                    "valid_citation_count": sum(item["valid_provenance"] for item in citations),
                    "reference_match_count": sum(item["matches_reference"] for item in citations),
                }
            )
        case_results.append(
            {
                "case_id": case.id,
                "sector": case.sector,
                "latency_ms": round(duration_ms, 3),
                "error_type": error_type,
                "extraneous_criterion_ids": extraneous,
                "criteria": criterion_results,
            }
        )

    sectors = sorted({case.sector for case in case_list})
    splits = sorted({case.split for case in case_list})
    sector_metrics = {
        sector: _metrics([record for record in criterion_records if record["sector"] == sector])
        for sector in sectors
    }
    split_metrics = {
        split: _metrics([record for record in criterion_records if record["split"] == split])
        for split in splits
    }
    return {
        "benchmark": "aergia-semantic-evidence-v1",
        "assessor": assessor_name,
        "dataset": {
            "name": "synthetic-semantic-evidence",
            "sha256": hashlib.sha256(json.dumps(
                [asdict(case) for case in case_list], sort_keys=True, ensure_ascii=False,
            ).encode()).hexdigest(),
            "case_count": len(case_list),
            "criterion_count": len(criterion_records),
            "sectors": {sector: sum(case.sector == sector for case in case_list) for sector in sectors},
            "splits": {split: sum(case.split == split for case in case_list) for split in splits},
            "excluded_job_text_count": sum(len(case.excluded_job_text) for case in case_list),
        },
        "overall": _metrics(criterion_records),
        "per_sector": sector_metrics,
        "per_split": split_metrics,
        "latency_ms": {
            "case_count": len(durations),
            "total": round(sum(durations), 3),
            "mean": round(statistics.mean(durations), 3) if durations else None,
            "p50": round(statistics.median(durations), 3) if durations else None,
            "p95": round(_percentile(durations, 0.95), 3) if durations else None,
        },
        "case_results": case_results,
    }


def format_benchmark_report(report: Mapping[str, Any]) -> str:
    overall = report["overall"]
    latency = report["latency_ms"]
    provenance = overall["provenance"]
    lines = [
        f"Assessor: {report['assessor']}",
        f"Corpus: {report['dataset']['case_count']} cases, {overall['criterion_count']} criteria",
        f"Exact status accuracy: {_format_rate(overall['exact_accuracy'])}",
        f"Assessment / decision coverage: {_format_rate(overall['assessment_coverage'])} / {_format_rate(overall['decision_coverage'])}",
        f"Abstentions: {overall['abstentions']} ({_format_rate(overall['abstention_rate'])})",
        f"Supported precision: {_format_rate(overall['supported_precision'])}",
        f"False supported: {overall['false_supported_count']} {overall['false_supported_by_expected_status']}",
        f"Evidence provenance: {provenance['valid_citations']}/{provenance['citation_count']} valid citations",
        f"Latency ms: mean {latency['mean']}, p50 {latency['p50']}, p95 {latency['p95']}",
        "Per sector:",
    ]
    for sector, metrics in report["per_sector"].items():
        lines.append(
            f"  {sector}: accuracy={_format_rate(metrics['exact_accuracy'])}, "
            f"coverage={_format_rate(metrics['decision_coverage'])}, "
            f"false_supported={metrics['false_supported_count']}, "
            f"supported_precision={_format_rate(metrics['supported_precision'])}"
        )
    lines.append("By split:")
    for split, metrics in report["per_split"].items():
        lines.append(
            f"  {split}: accuracy={_format_rate(metrics['exact_accuracy'])}, "
            f"coverage={_format_rate(metrics['decision_coverage'])}, "
            f"false_supported={metrics['false_supported_count']}, "
            f"supported_precision={_format_rate(metrics['supported_precision'])}"
        )
    return "\n".join(lines)


def _format_rate(value: object) -> str:
    return "n/a" if value is None else f"{float(value):.1%}"
