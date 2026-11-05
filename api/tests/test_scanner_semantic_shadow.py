"""Evidence boundary tests; no downloaded models or external requests required."""

from datetime import datetime, timezone
from hashlib import sha256

import httpx
import pytest

from app.scanner.requirements import (
    Concept, Expectation, ExpectationKind, Requirement, RequirementExtraction,
    RequirementImportance, RequirementLeaf, RequirementSource,
)
from app.scanner.results import EvidenceStatus
from app.scanner.semantic_evidence import (
    Judgment, LocalJSONJudge, LocalNLIJudge, ModelUnavailable, evaluate_shadow,
)
from app.scanner.service import ScannerService
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.scoring import score_semantic_analysis


def requirement(concept="Python"):
    return Requirement(
        id="requirement", source=RequirementSource(
            original_text="Python experience required", source_start=0, source_end=26,
            extraction_confidence=1, extractor_version="test",
        ), importance=RequirementImportance.REQUIRED, weight=1,
        expression=RequirementLeaf(
            kind="leaf", id="python", concept=Concept(name=concept, confidence=1),
            expectation=Expectation(kind=ExpectationKind.PRIOR_EXPERIENCE, confidence=1), confidence=1,
        ),
    )


def cv(text):
    return {"sections": [{"id": "experience", "type": "experience", "entries": [{
        "id": "role", "fields": [{"key": "description", "runs": [{"text": text}]}],
    }]}]}


class Judge:
    def __init__(self, name, status, quote=None):
        self.identity, self.status, self.quote, self.calls = name, status, quote, 0

    def assess(self, premise, hypothesis):
        self.calls += 1
        return Judgment(self.status, self.quote if self.quote is not None else premise)


def test_shadow_requires_exact_original_quotation():
    result = evaluate_shadow([requirement()], cv("Built Python APIs."), judge=Judge(
        "invented-evidence", EvidenceStatus.SUPPORTED, "Built production AI platforms.",
    ))
    assert result.judgments[0].status == EvidenceStatus.UNVERIFIABLE
    assert result.judgments[0].locations == []
    assert result.judgments[0].reason == "invalid_evidence"


def test_shadow_preserves_location_and_caches_by_model_requirement_and_cv():
    judge = Judge("cache-boundary", EvidenceStatus.SUPPORTED)
    first = evaluate_shadow([requirement()], cv("Built Python APIs."), judge=judge)
    assert first.judgments[0].locations[0].entry_id == "role"
    assert first.judgments[0].locations[0].excerpt == "Built Python APIs."
    assert not first.cache_hit
    assert evaluate_shadow([requirement()], cv("Built Python APIs."), judge=judge).cache_hit
    assert judge.calls == 1
    changed = evaluate_shadow([requirement("Java")], cv("Built Python APIs."), judge=judge)
    assert not changed.cache_hit
    changed = evaluate_shadow([requirement()], cv("Built Python services."), judge=judge)
    assert not changed.cache_hit


def test_shadow_outage_is_separate_and_not_cached():
    class Unavailable:
        identity = "outage"
        calls = 0

        def assess(self, premise, hypothesis):
            self.calls += 1
            raise ModelUnavailable("unavailable")

    judge = Unavailable()
    for _ in range(2):
        result = evaluate_shadow([requirement()], cv("Python"), judge=judge)
        assert result.status == "failed"
        assert result.judgments[0].reason == "model_unavailable"
    assert judge.calls == 2


def test_shadow_cannot_change_official_score():
    text = "Python experience required"
    extraction = RequirementExtraction(
        status="evaluated", source_hash=sha256(text.encode()).hexdigest(),
        extractor_version="test", requirements=[requirement()],
    )
    ordinary = ScannerService().scan_with_extraction(text, cv("Built Python APIs."), extraction)
    shadow = ScannerService(shadow_judge=Judge("no-score-credit", EvidenceStatus.CONFLICTING)).scan_with_extraction(
        text, cv("Built Python APIs."), extraction,
    )
    assert ordinary.semantic == shadow.semantic
    assert ordinary.lexical == shadow.lexical
    assert shadow.semantic_shadow.judgments[0].status == EvidenceStatus.CONFLICTING
    assert ordinary.semantic_shadow is None
    assert shadow.created_at <= datetime.now(timezone.utc)


def test_shadow_abstains_when_evidence_was_not_fully_retrieved():
    document = {"sections": [{"id": "work", "type": "experience", "entries": [{
        "id": str(i), "fields": [{"key": "description", "runs": [{"text": f"Unrelated task {i}."}]}],
    } for i in range(8)]}]}
    result = evaluate_shadow([requirement()], document, judge=Judge("bounded", EvidenceStatus.NOT_EVIDENCED))
    assert result.judgments[0].status == EvidenceStatus.UNVERIFIABLE
    assert result.judgments[0].reason == "processing_limit"


@pytest.mark.parametrize("endpoint", [
    "https://example.com", "http://example.com:11434", "http://localhost:11434",
    "http://127.0.0.1:11434/remote", "http://user:secret@127.0.0.1:11434",
    "http://127.0.0.1:11434?url=https://example.com",
])
def test_structured_backend_rejects_remote_or_ambiguous_origins(endpoint):
    with pytest.raises(ValueError):
        LocalJSONJudge(endpoint, "local:latest", "a" * 64)


def test_structured_backend_requires_installed_digest_and_exact_quote(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "local:fixed", "digest": "a" * 64}]})
        return httpx.Response(200, json={"message": {"content": '{"status":"supported","quote":"Built Python APIs."}'}})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    judge = LocalJSONJudge("http://127.0.0.1:11434", "local:fixed", "a" * 64)
    result = evaluate_shadow([requirement()], cv("Built Python APIs."), judge=judge)
    assert result.judgments[0].status == EvidenceStatus.SUPPORTED
    assert [request.url.path for request in requests] == ["/api/tags", "/api/chat", "/api/tags"]


def test_nli_requires_immutable_revision_and_conservative_threshold():
    with pytest.raises(ValueError):
        LocalNLIJudge("some-model", "main")
    with pytest.raises(ValueError):
        LocalNLIJudge("some-model", "a" * 40, threshold=0.5)


def test_official_evidence_limit_withholds_score_and_never_leaves_dangling_citations():
    requirements = []
    for index in range(6):
        item = requirement()
        item.id = f"r-{index}"
        item.expression.id = f"leaf-{index}"
        requirements.append(item)
    document = {"sections": [{"id": "work", "type": "experience", "entries": [{
        "id": str(index), "fields": [{"key": "description", "runs": [{"text": "Built Python APIs."}]}],
    } for index in range(200)]}]}
    result = evaluate_semantic_coverage(requirements, document)
    assert result.status == "not_evaluated"
    assert result.uncertainty_reason == "processing_limit"
    assert len(result.evidence) == 1_000
    assert result.requirements[-1].status == "unverifiable"
    assert result.requirements[-1].uncertainty_reason == "processing_limit"
    retained = {item.id for item in result.evidence}
    assert all(set(item.expression.evidence_ids) <= retained for item in result.requirements)
    assert score_semantic_analysis(result, requirements).job_fit is None
