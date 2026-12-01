"""Scanner engine matcher: retrieval + guarded adjudication per obligation leaf, aggregated through the shared status engine."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence

from app.scanner.aggregation import evaluate_requirement
from app.scanner.cv_text import CVTextField, flatten_cv_text
from app.scanner.requirements import (
    ExamplesExpression,
    Requirement,
    RequirementLeaf,
)
from app.scanner.results import (
    AnalysisStatus,
    ConstraintEvidence,
    CVLocation,
    Evidence,
    EvidenceMethod,
    EvidenceStatus,
    EvidenceStrength,
    SemanticAnalysis,
)
from app.scanner.engine.judges import leaf_hypothesis
from app.scanner.engine.contracts import (
    Adjudicator,
    CandidateEvidenceIndex,
    EvidenceClaim,
    EvidenceRetriever,
    EvidenceSourceInfo,
)
from app.scanner.engine.evidence_index import split_sentences

ConstraintEvaluator = Callable[[RequirementLeaf, Sequence[CVTextField]], list[ConstraintEvidence]]

_PRECEDENCE: dict[EvidenceStatus, int] = {
    EvidenceStatus.CONFLICTING: 0,
    EvidenceStatus.SUPPORTED: 1,
    EvidenceStatus.PARTIAL: 2,
    EvidenceStatus.UNVERIFIABLE: 3,
    EvidenceStatus.NOT_EVIDENCED: 4,
}
_CORPORA = ("document", "library")
_STRENGTH: dict[EvidenceStatus, EvidenceStrength] = {
    EvidenceStatus.SUPPORTED: EvidenceStrength.DIRECT_DEMONSTRATION,
    EvidenceStatus.PARTIAL: EvidenceStrength.PARTIAL_TRANSFER,
    EvidenceStatus.CONFLICTING: EvidenceStrength.UNSUPPORTED,
    EvidenceStatus.UNVERIFIABLE: EvidenceStrength.UNSUPPORTED,
}


def document_index(cv: object) -> CandidateEvidenceIndex:
    """Build a quote-anchored evidence index from the CV document text."""

    fields = flatten_cv_text(cv)
    sources: list[EvidenceSourceInfo] = []
    claims: list[EvidenceClaim] = []

    for field in fields:
        sentences = split_sentences(field.text)
        if not sentences:
            continue
        src_key = hashlib.sha1(
            f"{field.section_type}|{field.entry_id}|{field.field_path}".encode("utf-8")
        ).hexdigest()[:16]
        source_id = f"docsrc:{src_key}"
        sources.append(
            EvidenceSourceInfo(
                source_id=source_id,
                kind="document",
                entry_id=field.entry_id,
                field_path=field.field_path,
                narrative_hash=hashlib.sha256(field.text.encode("utf-8")).hexdigest(),
                identity={"section_type": field.section_type},
                facts=[],
            )
        )
        for sentence_index, (sentence, start, end) in enumerate(sentences):
            claims.append(
                EvidenceClaim(
                    id=f"doc:{src_key}#{sentence_index:04d}",
                    source_id=source_id,
                    corpus="document",
                    statement=sentence,
                    excerpt=sentence,
                    excerpt_start=start,
                    excerpt_end=end,
                    entry_id=field.entry_id,
                    row_index=None,
                    field_path=field.field_path,
                    section_hint=field.section_type,
                )
            )

    serialized = json.dumps(
        [[field.section_type, field.entry_id, field.field_path, field.text] for field in fields],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    library_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return CandidateEvidenceIndex(library_hash=library_hash, sources=sources, claims=claims)


def _merge_indexes(
    doc_idx: CandidateEvidenceIndex,
    library_index: CandidateEvidenceIndex | None,
) -> CandidateEvidenceIndex:
    if library_index is None:
        return doc_idx
    combined_hash = hashlib.sha256(
        f"{doc_idx.library_hash}:{library_index.library_hash}".encode("utf-8")
    ).hexdigest()
    return CandidateEvidenceIndex(
        library_hash=combined_hash,
        sources=[*doc_idx.sources, *library_index.sources],
        claims=[*doc_idx.claims, *library_index.claims],
    )


def _walk_leaves(node: object) -> list[RequirementLeaf]:
    if isinstance(node, RequirementLeaf):
        return [node]
    if isinstance(node, ExamplesExpression):
        return [
            *_walk_leaves(node.subject),
            *[leaf for example in node.examples for leaf in _walk_leaves(example)],
        ]
    return [
        leaf
        for child in getattr(node, "children", [])
        for leaf in _walk_leaves(child)
    ]


def _unique_leaves(requirement: Requirement) -> list[RequirementLeaf]:
    seen: set[str] = set()
    leaves: list[RequirementLeaf] = []
    for leaf in _walk_leaves(requirement.expression):
        if leaf.id in seen:
            continue
        seen.add(leaf.id)
        leaves.append(leaf)
    return leaves


class Scanner2Matcher:
    """Retrieve, adjudicate, bundle, and aggregate requirement leaves."""

    def __init__(
        self,
        retriever: EvidenceRetriever,
        adjudicator: Adjudicator,
        *,
        top_k: int = 3,
        constraint_evaluator: ConstraintEvaluator | None = None,
        matcher_version: str = "scanner2-matcher-v1",
        max_evidence: int = 1000,
    ) -> None:
        self._retriever = retriever
        self._adjudicator = adjudicator
        self._top_k = top_k
        self._constraint_evaluator = constraint_evaluator
        self._matcher_version = matcher_version
        self._max_evidence = max_evidence

    def _constraint_evidence(
        self, leaf: RequirementLeaf, fields: Sequence[CVTextField]
    ) -> list[ConstraintEvidence]:
        if not leaf.constraints:
            return []
        if self._constraint_evaluator is not None:
            return self._constraint_evaluator(leaf, fields)
        return [
            ConstraintEvidence(
                constraint_id=constraint.id,
                status=EvidenceStatus.UNVERIFIABLE,
                evidence_text=None,
                observation="deterministic_check_pending",
            )
            for constraint in leaf.constraints
        ]

    def _leaf_bundles(
        self,
        leaf: RequirementLeaf,
        index: CandidateEvidenceIndex,
        fields: Sequence[CVTextField],
        claim_by_id: dict[str, EvidenceClaim],
        *,
        counter: int,
    ) -> tuple[list[Evidence], int]:
        hypothesis = leaf_hypothesis(leaf)
        hits = self._retriever.retrieve(hypothesis, index, top_k=self._top_k)
        claims = [claim_by_id[hit.claim_id] for hit in hits if hit.claim_id in claim_by_id]
        verdicts = self._adjudicator.adjudge(hypothesis, claims, index=index)

        constraints = self._constraint_evidence(leaf, fields)
        bundles: list[Evidence] = []
        for corpus in _CORPORA:
            corpus_verdicts = [
                verdict
                for verdict in verdicts
                if verdict.claim_id in claim_by_id
                and claim_by_id[verdict.claim_id].corpus == corpus
            ]
            if not corpus_verdicts:
                continue
            best = min(corpus_verdicts, key=lambda verdict: _PRECEDENCE[verdict.status])
            if best.status is EvidenceStatus.NOT_EVIDENCED:
                continue
            claim = claim_by_id[best.claim_id]  # type: ignore[index]
            counter += 1
            bundles.append(
                Evidence(
                    id=f"ev-{leaf.id}-{counter}",
                    locations=[
                        CVLocation(
                            section_id=None,
                            section_type=claim.section_hint,
                            entry_id=claim.entry_id,
                            field_path=claim.field_path,
                            excerpt=claim.statement[:2000],
                        )
                    ],
                    concept_status=best.status,
                    expectation_status=best.status,
                    constraints=constraints,
                    confidence=best.confidence,
                    method=EvidenceMethod.MODEL_INFERENCE,
                    strength=_STRENGTH[best.status],
                )
            )
        return bundles, counter

    def evaluate(
        self,
        requirements: Sequence[Requirement],
        cv: object,
        *,
        library_index: CandidateEvidenceIndex | None = None,
    ) -> SemanticAnalysis:
        doc_idx = document_index(cv)
        combined = _merge_indexes(doc_idx, library_index)
        fields = flatten_cv_text(cv)
        claim_by_id = {claim.id: claim for claim in combined.claims}

        evidence_by_node: dict[str, list[Evidence]] = {}
        all_evidence: list[Evidence] = []
        counter = 0
        limited = False

        for requirement in requirements:
            if limited:
                break
            for leaf in _unique_leaves(requirement):
                if limited:
                    break
                bundles, counter = self._leaf_bundles(
                    leaf, combined, fields, claim_by_id, counter=counter
                )
                evidence_by_node[leaf.id] = bundles
                all_evidence.extend(bundles)
                if len(all_evidence) > self._max_evidence:
                    limited = True

        if limited:
            return SemanticAnalysis(
                status=AnalysisStatus.NOT_EVALUATED,
                requirements=[],
                evidence=all_evidence[: self._max_evidence],
                summary=None,
                uncertainty_reason="processing_limit",
                uncertainty_detail=None,
            )

        evaluations = [
            evaluate_requirement(requirement, evidence_by_node)
            for requirement in requirements
        ]
        return SemanticAnalysis(
            status=AnalysisStatus.EVALUATED,
            requirements=evaluations,
            evidence=all_evidence,
            summary=None,
            uncertainty_reason=None,
            uncertainty_detail=None,
        )


__all__ = ["ConstraintEvaluator", "Scanner2Matcher", "document_index"]
