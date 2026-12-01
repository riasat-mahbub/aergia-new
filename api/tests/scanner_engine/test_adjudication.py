from app.scanner.results import EvidenceStatus
from app.scanner.engine.adjudication import FakeAdjudicator, GuardedAdjudicator
from app.scanner.engine.contracts import (
    AdjudicationVerdict,
    CandidateEvidenceIndex,
    EvidenceClaim,
)
from app.scanner.engine.judges import Judgment, ModelUnavailable

_INDEX = CandidateEvidenceIndex(library_hash="0" * 8)
_FLOOR = 0.9


class ScriptedJudge:
    """EvidenceJudge that serves scripted Judgments from a queue or premise map."""

    def __init__(
        self,
        queue: list[Judgment] | None = None,
        *,
        by_premise: dict[str, Judgment] | None = None,
    ) -> None:
        self._queue = list(queue or [])
        self._by_premise = dict(by_premise or {})
        self.calls: list[tuple[str, str]] = []

    @property
    def identity(self) -> str:
        return "scripted"

    def assess(self, premise: str, hypothesis: str) -> Judgment:
        self.calls.append((premise, hypothesis))
        if self._queue:
            return self._queue.pop(0)
        return self._by_premise[premise]


class _UnavailableJudge:
    @property
    def identity(self) -> str:
        return "unavailable"

    def assess(self, premise: str, hypothesis: str) -> Judgment:
        raise ModelUnavailable("judge offline")


class _ForbiddenJudge:
    @property
    def identity(self) -> str:
        return "forbidden"

    def assess(self, premise: str, hypothesis: str) -> Judgment:
        raise AssertionError("judge must not be called")


def _claim(claim_id: str, statement: str) -> EvidenceClaim:
    return EvidenceClaim(
        id=claim_id,
        source_id="source-1",
        statement=statement,
        excerpt=statement,
        excerpt_start=0,
        excerpt_end=len(statement),
        field_path="experience.0.description",
    )


def test_supported_passes_with_quote() -> None:
    claim = _claim("c1", "Built and shipped the payments API")
    judge = ScriptedJudge([Judgment(EvidenceStatus.SUPPORTED, "shipped the payments API")])

    verdicts = GuardedAdjudicator(judge).adjudge("The candidate shipped a payments API.", [claim], index=_INDEX)

    assert len(verdicts) == 1
    verdict = verdicts[0]
    assert verdict.status is EvidenceStatus.SUPPORTED
    assert verdict.quote == "shipped the payments API"
    assert verdict.confidence == _FLOOR
    assert verdict.reason == "judge_assessment"
    assert verdict.claim_id == "c1"


def test_missing_quote_downgrades() -> None:
    claim = _claim("c1", "Built and shipped the payments API")
    judge = ScriptedJudge([Judgment(EvidenceStatus.SUPPORTED, None)])

    verdict = GuardedAdjudicator(judge).adjudge("hypothesis", [claim], index=_INDEX)[0]

    assert verdict.status is EvidenceStatus.UNVERIFIABLE
    assert verdict.reason == "invalid_evidence"
    assert verdict.quote == ""
    assert verdict.confidence == 0.0


def test_fabricated_quote_downgrades() -> None:
    claim = _claim("c1", "Built and shipped the payments API")
    judge = ScriptedJudge([Judgment(EvidenceStatus.SUPPORTED, "invented text")])

    verdict = GuardedAdjudicator(judge).adjudge("hypothesis", [claim], index=_INDEX)[0]

    assert verdict.status is EvidenceStatus.UNVERIFIABLE
    assert verdict.reason == "invalid_evidence"
    assert verdict.quote == ""
    assert verdict.confidence == 0.0


def test_negation_guard_downgrades_supported() -> None:
    claim = _claim("c1", "No production experience with Kubernetes, only a tutorial")
    judge = ScriptedJudge([Judgment(EvidenceStatus.SUPPORTED, "production experience with Kubernetes")])

    verdict = GuardedAdjudicator(judge).adjudge("hypothesis", [claim], index=_INDEX)[0]

    assert verdict.status is EvidenceStatus.CONFLICTING
    assert verdict.reason == "negation_context"
    assert verdict.quote == "production experience with Kubernetes"
    assert verdict.confidence == _FLOOR


def test_negation_far_away_does_not_downgrade() -> None:
    statement = "not " + ("worked on unrelated projects. " * 3) + "shipped the payments API"
    claim = _claim("c1", statement)
    judge = ScriptedJudge([Judgment(EvidenceStatus.SUPPORTED, "shipped the payments API")])

    verdict = GuardedAdjudicator(judge).adjudge("hypothesis", [claim], index=_INDEX)[0]

    assert verdict.status is EvidenceStatus.SUPPORTED
    assert verdict.reason == "judge_assessment"
    assert verdict.quote == "shipped the payments API"


def test_conflicting_passes_with_floor_confidence() -> None:
    claim = _claim("c1", "Built and shipped the payments API")
    judge = ScriptedJudge([Judgment(EvidenceStatus.CONFLICTING, "shipped the payments API")])

    verdict = GuardedAdjudicator(judge).adjudge("hypothesis", [claim], index=_INDEX)[0]

    assert verdict.status is EvidenceStatus.CONFLICTING
    assert verdict.confidence == _FLOOR
    assert verdict.reason == "judge_assessment"
    assert verdict.quote == "shipped the payments API"


def test_model_unavailable_short_circuits() -> None:
    claims = [
        _claim("c1", "Built and shipped the payments API"),
        _claim("c2", "Maintained the billing service"),
    ]

    verdicts = GuardedAdjudicator(_UnavailableJudge()).adjudge("hypothesis", claims, index=_INDEX)

    assert len(verdicts) == 1
    verdict = verdicts[0]
    assert verdict.claim_id is None
    assert verdict.status is EvidenceStatus.UNVERIFIABLE
    assert verdict.quote == ""
    assert verdict.confidence == 0.0
    assert verdict.reason == "model_unavailable"


def test_empty_claims_skip_judge() -> None:
    verdicts = GuardedAdjudicator(_ForbiddenJudge()).adjudge("hypothesis", [], index=_INDEX)

    assert verdicts == []


def test_fake_adjudicator_unscripted_default() -> None:
    scripted = AdjudicationVerdict(
        claim_id="c1",
        status=EvidenceStatus.PARTIAL,
        quote="shipped",
        confidence=0.5,
        reason="judge_assessment",
    )
    adjudicator = FakeAdjudicator({"c1": scripted})
    claims = [
        _claim("c1", "Built and shipped the payments API"),
        _claim("c2", "Maintained the billing service"),
    ]

    verdicts = adjudicator.adjudge("hypothesis", claims, index=_INDEX)

    assert len(verdicts) == 2
    assert verdicts[0] == scripted
    assert verdicts[1].claim_id == "c2"
    assert verdicts[1].status is EvidenceStatus.NOT_EVIDENCED
    assert verdicts[1].confidence == 0.0
    assert verdicts[1].reason == "unscripted"
