from copy import deepcopy
from datetime import date

import pytest

from app.scanner import extraction, matching
from app.scanner.extraction import ScannerRequirementExtractor, extract_requirements_from_entities
from app.services.requirement_extractor import GlinerRuntime, RequirementExtractionError


def _cv():
    return {"sections": [{"id": "work", "type": "experience", "data": [
        {"id": "first", "position": "Developer", "description": "Built Python APIs."},
        {"id": "second", "position": "Developer", "description": "Deployed Docker services."},
    ]}]}


def test_incremental_matching_reuses_unchanged_entries_and_matches_full_evaluation(monkeypatch):
    requirements = extract_requirements_from_entities(
        "Requirements\nExperience with Python and Docker.", {"entities": {}},
    ).requirements
    assert requirements
    original = matching._uncached_evidence_for_leaf
    calls = []

    def record(leaf, fields, as_of, **kwargs):
        calls.append(tuple(field.entry_id for field in fields))
        return original(leaf, fields, as_of, **kwargs)

    matching._cached_group_evidence.cache_clear()
    monkeypatch.setattr(matching, "_uncached_evidence_for_leaf", record)
    cv = _cv()
    matching.evaluate_semantic_coverage(requirements, cv, as_of=date(2026, 11, 6))
    assert calls
    calls.clear()

    # Layout changes do not change the semantic AST text.
    cv["sections"][0]["style"] = {"subsection": {"entry_gap": "tight"}}
    matching.evaluate_semantic_coverage(requirements, cv, as_of=date(2026, 11, 6))
    assert calls == []

    cv["sections"][0]["data"][0]["description"] = "Built Python and Docker APIs."
    incremental = matching.evaluate_semantic_coverage(requirements, cv, as_of=date(2026, 11, 6))
    assert calls and all(set(group) == {"first"} for group in calls)
    monkeypatch.setattr(matching, "_evidence_for_leaf", original)
    full = matching.evaluate_semantic_coverage(requirements, cv, as_of=date(2026, 11, 6))
    assert incremental == full


@pytest.mark.parametrize("edit", ["delete", "reorder", "disable", "negate"])
def test_incremental_matching_removes_old_evidence_and_preserves_current_citations(monkeypatch, edit):
    requirements = extract_requirements_from_entities(
        "Requirements\nExperience with Python and Docker.", {"entities": {}},
    ).requirements
    cv = _cv()
    matching._cached_group_evidence.cache_clear()
    old = matching.evaluate_semantic_coverage(requirements, cv)
    # Caller-owned evidence must never mutate a later cached result.
    if old.evidence:
        old.evidence[0].locations[0].excerpt = "corrupted by caller"
    if edit == "delete":
        cv["sections"][0]["data"].pop(0)
    elif edit == "reorder":
        cv["sections"][0]["data"].reverse()
    elif edit == "disable":
        cv["sections"][0]["enabled"] = False
    else:
        cv["sections"][0]["data"][0]["description"] = "Never used Python."
    incremental = matching.evaluate_semantic_coverage(requirements, cv)
    monkeypatch.setattr(matching, "_evidence_for_leaf", matching._uncached_evidence_for_leaf)
    assert incremental == matching.evaluate_semantic_coverage(requirements, cv)


def test_constraints_are_reassessed_across_the_whole_document(monkeypatch):
    requirements = extract_requirements_from_entities(
        "Requirements\nAt least 3 years of Python experience.", {"entities": {}},
    ).requirements
    assert any(leaf.constraints for req in requirements for leaf in matching._walk_leaves(req.expression))
    cv = _cv()
    cv["sections"][0]["data"][0].update(start_date="2021-01", end_date="2025-01")
    matching.evaluate_semantic_coverage(requirements, cv)
    cv["sections"][0]["data"][0].update(start_date="2024-01", end_date="2025-01")
    incremental = matching.evaluate_semantic_coverage(requirements, cv)
    monkeypatch.setattr(matching, "_evidence_for_leaf", matching._uncached_evidence_for_leaf)
    assert incremental == matching.evaluate_semantic_coverage(requirements, cv)


def test_job_extraction_is_reused_across_scanner_instances_but_not_jobs_or_versions(monkeypatch):
    class Provider:
        model_name = "fixture"
        revision = "one"

        def __init__(self):
            self.calls = 0

        def extract_raw_spans(self, source):
            self.calls += 1
            return {"entities": {}}

    provider = Provider()
    monkeypatch.setattr(extraction, "get_requirement_extractor", lambda: provider)
    extraction._cached_provider_extraction.cache_clear()
    job = "Requirements\nExperience with Python."
    first = ScannerRequirementExtractor().extract(job)
    expected = deepcopy(first)
    first.requirements.clear()
    assert ScannerRequirementExtractor().extract(job) == expected
    assert provider.calls == 1
    ScannerRequirementExtractor().extract(job.replace("Python", "Docker"))
    assert provider.calls == 2
    provider.revision = "two"
    ScannerRequirementExtractor().extract(job)
    assert provider.calls == 3


def test_failed_job_extraction_can_retry(monkeypatch):
    class Provider:
        def __init__(self):
            self.calls = 0

        def extract_raw_spans(self, source):
            self.calls += 1
            if self.calls == 1:
                raise RequirementExtractionError()
            return {"entities": {}}

    provider = Provider()
    monkeypatch.setattr(extraction, "get_requirement_extractor", lambda: provider)
    extraction._cached_provider_extraction.cache_clear()
    scanner = ScannerRequirementExtractor()
    job = "Requirements\nExperience with Python."
    with pytest.raises(RequirementExtractionError):
        scanner.extract(job)
    assert scanner.extract(job).status == "evaluated"
    assert provider.calls == 2


def test_shared_runtime_reuses_inference_and_separates_labels_and_model_versions():
    class Model:
        calls = 0

        def extract_entities(self, source, labels, **kwargs):
            self.calls += 1
            return {"entities": {}}

    model = Model()
    runtime = GlinerRuntime(model=model)
    labels = {"hard_skill": "Named technical skills"}
    runtime.extract_entities("Python", labels)
    runtime.extract_entities("Python", labels)
    assert model.calls == 1
    runtime.extract_entities("Python", {"responsibility": "Job responsibilities"})
    runtime.extract_entities("Docker", labels)
    runtime.revision = "new-model-revision"
    runtime.extract_entities("Python", labels)
    assert model.calls == 4
