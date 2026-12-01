"""Guarded NLI adjudication: quote-verified verdicts with negation-context and abstention guards."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from app.scanner.results import EvidenceStatus
from app.scanner.engine.judges import EvidenceJudge, Judgment, ModelUnavailable
from app.scanner.engine.contracts import (
    AdjudicationVerdict,
    CandidateEvidenceIndex,
    EvidenceClaim,
)

NEGATION_RE: re.Pattern[str] = re.compile(
    r"\b(?:no|not|never|without|lacks?|neither|nor)\b",
    re.IGNORECASE,
)
DEFAULT_NEGATION_WINDOW: int = 65

_QUOTED_STATUSES = frozenset(
    {EvidenceStatus.SUPPORTED, EvidenceStatus.PARTIAL, EvidenceStatus.CONFLICTING}
)


def _confidence(status: EvidenceStatus, confidence_floor: float) -> float:
    if status in {EvidenceStatus.SUPPORTED, EvidenceStatus.CONFLICTING}:
        return confidence_floor
    if status is EvidenceStatus.PARTIAL:
        return 0.5
    return 0.0


class GuardedAdjudicator:
    """NLI judgments constrained by exact quotes and local negation context."""

    def __init__(
        self,
        judge: EvidenceJudge,
        *,
        confidence_floor: float = 0.9,
        negation_window: int = DEFAULT_NEGATION_WINDOW,
    ) -> None:
        self._judge = judge
        self._confidence_floor = confidence_floor
        self._negation_window = negation_window

    def _verify_quote(self, claim: EvidenceClaim, judgment: Judgment) -> AdjudicationVerdict:
        status = judgment.status
        quote = (judgment.quote or "").strip()

        # Guard 1: a positive verdict must quote the evidence verbatim.
        if status in _QUOTED_STATUSES and (not quote or quote not in claim.statement):
            return AdjudicationVerdict(
                claim_id=claim.id,
                status=EvidenceStatus.UNVERIFIABLE,
                quote="",
                confidence=0.0,
                reason="invalid_evidence",
            )

        # Guard 2: a negated clause cannot support the hypothesis.
        if status is EvidenceStatus.SUPPORTED:
            position = claim.statement.find(quote)
            window = claim.statement[max(0, position - self._negation_window) : position]
            if NEGATION_RE.search(window):
                return AdjudicationVerdict(
                    claim_id=claim.id,
                    status=EvidenceStatus.CONFLICTING,
                    quote=quote,
                    confidence=self._confidence_floor,
                    reason="negation_context",
                )

        reason = "abstained" if status is EvidenceStatus.UNVERIFIABLE else "judge_assessment"
        return AdjudicationVerdict(
            claim_id=claim.id,
            status=status,
            quote=quote if status in _QUOTED_STATUSES else "",
            confidence=_confidence(status, self._confidence_floor),
            reason=reason,
        )

    def adjudge(
        self,
        hypothesis: str,
        claims: Sequence[EvidenceClaim],
        *,
        index: CandidateEvidenceIndex,
    ) -> list[AdjudicationVerdict]:
        verdicts: list[AdjudicationVerdict] = []
        for claim in claims:
            try:
                judgment = self._judge.assess(premise=claim.statement, hypothesis=hypothesis)
            except ModelUnavailable:
                return [
                    AdjudicationVerdict(
                        claim_id=None,
                        status=EvidenceStatus.UNVERIFIABLE,
                        quote="",
                        confidence=0.0,
                        reason="model_unavailable",
                    )
                ]
            verdicts.append(self._verify_quote(claim, judgment))
        return verdicts


class FakeAdjudicator:
    """Deterministic adjudicator for tests and offline composition."""

    def __init__(self, scripted: Mapping[str, AdjudicationVerdict]) -> None:
        self._scripted = dict(scripted)

    def adjudge(
        self,
        hypothesis: str,
        claims: Sequence[EvidenceClaim],
        *,
        index: CandidateEvidenceIndex,
    ) -> list[AdjudicationVerdict]:
        return [
            self._scripted.get(
                claim.id,
                AdjudicationVerdict(
                    claim_id=claim.id,
                    status=EvidenceStatus.NOT_EVIDENCED,
                    quote="",
                    confidence=0.0,
                    reason="unscripted",
                ),
            )
            for claim in claims
        ]


__all__ = [
    "DEFAULT_NEGATION_WINDOW",
    "FakeAdjudicator",
    "GuardedAdjudicator",
    "NEGATION_RE",
]
