import json
from dataclasses import replace

import pytest

from app.scanner.benchmark import (
    AssessorOutput, Citation, CriterionJudgment, EVIDENCE_STATUSES,
    existing_scanner_assessor, judge_assessor, load_cases, run_benchmark,
)
from app.scanner.semantic_evidence import Judgment, ModelUnavailable
from app.scanner.results import EvidenceStatus


def test_corpus_covers_status_sector_split_and_exact_original_anchors():
    cases = load_cases()
    assert len(cases) == 14
    assert sum(len(case.criteria) for case in cases) == 43
    assert {case.sector for case in cases} == {"banking", "customer_support", "software_ai"}
    assert {case.split for case in cases} == {"development", "held_out"}
    assert {criterion.expected_status for case in cases for criterion in case.criteria} == set(EVIDENCE_STATUSES)
    for case in cases:
        # A plugin's safe serializable input must never contain the answers.
        assert "expected_status" not in json.dumps(case.as_dict())
        assert "reference_evidence" not in json.dumps(case.as_dict())


def test_benchmark_metrics_detect_false_credit_invalid_citations_and_abstentions():
    case = load_cases()[0]
    predictions = {criterion.id: CriterionJudgment("unverifiable") for criterion in case.criteria}
    predictions[case.criteria[2].id] = CriterionJudgment("supported", (Citation("fake", "fake", "invented"),))
    report = run_benchmark([case], lambda _case: AssessorOutput(predictions))
    overall = report["overall"]
    assert overall["false_supported_count"] == 1
    assert overall["supported_precision"] == 0
    assert overall["abstentions"] == 3
    assert overall["provenance"]["invalid_citations"] == 1
    assert report["per_sector"]["banking"]["criterion_count"] == 4
    assert len(report["dataset"]["sha256"]) == 64
    assert case.job_text not in json.dumps(report)
    assert "invented" not in json.dumps(report)


def test_benchmark_errors_become_missing_assessments_without_leaking_error_text():
    def fail(_case):
        raise RuntimeError("secret source evidence should not be included")

    report = run_benchmark(load_cases()[:1], fail)
    assert report["overall"]["missing_judgments"] == 4
    assert report["case_results"][0]["error_type"] == "RuntimeError"
    assert "secret source" not in json.dumps(report)


def test_invalid_reference_anchor_is_rejected_before_assessment():
    case = load_cases()[0].as_dict()
    case["scanner_concepts"] = {item["id"]: item["scanner_concept"] for item in case["criteria"]}
    for criterion in case["criteria"]:
        criterion["expected_status"] = "supported"
    case["criteria"][0]["reference_evidence"] = [{
        "entry_id": "invented", "field_path": "sections[0].data[0][description]", "quote": "not present",
    }]
    with pytest.raises(ValueError, match="provenance"):
        load_cases([case])


def test_local_judge_adapter_abstains_on_invented_quotes_and_model_outages():
    class Invalid:
        def assess(self, premise, hypothesis):
            return Judgment(EvidenceStatus.SUPPORTED, "invented evidence")

    case = load_cases()[0]
    assert all(item.status == "unverifiable" for item in judge_assessor(Invalid())(case).judgments.values())

    class Unavailable:
        calls = 0

        def assess(self, premise, hypothesis):
            self.calls += 1
            raise ModelUnavailable("unavailable")

    judge = Unavailable()
    result = judge_assessor(judge)(case)
    assert judge.calls == 1
    assert all(item.status == "unverifiable" for item in result.judgments.values())


def test_scanner_baseline_never_reads_gold_labels_or_drops_production_qualifier():
    case = next(case for case in load_cases() if case.id == "software-ai-04-data-engineer")
    original = existing_scanner_assessor(case)
    changed_gold = replace(case, criteria=tuple(replace(item, expected_status="supported") for item in case.criteria))
    assert existing_scanner_assessor(changed_gold) == original
    assert original.judgments["sw4-kafka-production"].status != "supported"


def test_corpus_employer_disclosures_are_excluded_by_production_normalizer():
    from app.scanner.extraction import extract_requirements_from_entities

    for case in load_cases():
        extraction = extract_requirements_from_entities(case.job_text, {})
        assert not any(
            excluded in requirement.source.original_text or requirement.source.original_text in excluded
            for requirement in extraction.requirements for excluded in case.excluded_job_text
        )
