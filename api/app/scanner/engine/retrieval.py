"""Hybrid BM25 + embedding claim retrieval with RRF fusion; punctuation-bearing tech tokens stay whole."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Sequence

from app.scanner.engine.contracts import (
    CandidateEvidenceIndex,
    EmbeddingFunction,
    RetrievalHit,
)

# Characters that stay inside a token instead of acting as separators. This is
# what keeps "ci/cd", "c++", "c#", "node.js", "asp.net-core" and "snake_case"
# searchable instead of being shredded by punctuation splitting.
_KEEP_CHARS: frozenset[str] = frozenset("+#./-_")
_K1 = 1.5
_B = 0.75
_DEFAULT_WEIGHT = 0.5


def tokenize(text: str) -> list[str]:
    """Split text into lowercase tokens, preserving tech punctuation inside tokens.

    Tokens are split on whitespace and on any character that is neither
    alphanumeric nor one of ``+ # . / - _``. A token with no alphanumeric
    characters (for example ``-`` or ``/``) is dropped.
    """
    if not text:
        return []
    normalized = unicodedata.normalize("NFKC", text).casefold()
    tokens: list[str] = []
    current: list[str] = []
    for char in normalized:
        if char.isalnum() or char in _KEEP_CHARS:
            current.append(char)
        else:
            _flush_token(tokens, current)
    _flush_token(tokens, current)
    return tokens


def _flush_token(tokens: list[str], current: list[str]) -> None:
    if not current:
        return
    token = "".join(current).rstrip(".")
    current.clear()
    if token and any(char.isalnum() for char in token):
        tokens.append(token)


class BM25Index:
    """In-process Okapi BM25 index over (claim_id, statement) pairs."""

    def __init__(self, claims: Sequence[tuple[str, str]]) -> None:
        self._claim_ids: list[str] = []
        self._term_freqs: list[dict[str, int]] = []
        self._lengths: list[int] = []
        doc_freqs: dict[str, int] = {}

        for claim_id, statement in claims:
            tokens = tokenize(statement)
            term_freq: dict[str, int] = {}
            for token in tokens:
                term_freq[token] = term_freq.get(token, 0) + 1
            self._claim_ids.append(claim_id)
            self._term_freqs.append(term_freq)
            self._lengths.append(len(tokens))
            for term in term_freq:
                doc_freqs[term] = doc_freqs.get(term, 0) + 1

        self._size = len(self._claim_ids)
        total_length = sum(self._lengths)
        self._avgdl = total_length / self._size if self._size else 0.0
        # The +1 keeps the idf strictly positive, unlike the raw Robertson/Sparck
        # Jones form which zeroes out terms that occur in half the corpus.
        self._idf = {
            term: math.log(1.0 + (self._size - freq + 0.5) / (freq + 0.5))
            for term, freq in doc_freqs.items()
        }

    def search(self, query: str) -> list[tuple[str, float]]:
        """Return every claim with a positive score, best first."""
        if not self._size:
            return []
        query_terms = list(dict.fromkeys(tokenize(query)))
        if not query_terms or self._avgdl <= 0.0:
            return []

        scored: list[tuple[str, float]] = []
        for claim_id, term_freq, length in zip(
            self._claim_ids, self._term_freqs, self._lengths, strict=True
        ):
            score = 0.0
            for term in query_terms:
                frequency = term_freq.get(term, 0)
                if not frequency:
                    continue
                denominator = frequency + _K1 * (
                    1.0 - _B + _B * length / self._avgdl
                )
                score += (
                    self._idf[term]
                    * frequency
                    * (_K1 + 1.0)
                    / denominator
                )
            if score > 0.0:
                scored.append((claim_id, score))

        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored


class HybridRetriever:
    """Reciprocal-rank fusion of BM25 and embedding similarity over claims."""

    def __init__(
        self,
        embedding_fn: EmbeddingFunction | None = None,
        *,
        bm25_weight: float = _DEFAULT_WEIGHT,
        embedding_weight: float = _DEFAULT_WEIGHT,
        rrf_k: int = 60,
    ) -> None:
        self._embedding_fn = embedding_fn
        self._bm25_weight = bm25_weight
        self._embedding_weight = embedding_weight
        self._rrf_k = rrf_k
        self._claim_vectors: dict[tuple[str, str], list[float]] = {}

    def retrieve(
        self, query: str, index: CandidateEvidenceIndex, *, top_k: int = 3
    ) -> list[RetrievalHit]:
        limit = max(0, top_k)
        if limit == 0 or not index.claims or not query.strip():
            return []

        claims = index.claims
        bm25_ranked = BM25Index(
            [(claim.id, claim.statement) for claim in claims]
        ).search(query)

        embedding_ranked: list[tuple[str, float]] = []
        if self._embedding_fn is not None:
            embedding_ranked = self._rank_by_embedding(query, index)

        fused: dict[str, float] = {}
        self._apply_rrf(fused, bm25_ranked, self._bm25_weight)
        self._apply_rrf(fused, embedding_ranked, self._embedding_weight)
        if not fused:
            return []

        ordered = sorted(fused.items(), key=lambda item: (-item[1], item[0]))[
            :limit
        ]
        return [
            RetrievalHit(claim_id=claim_id, score=round(score, 6), rank=rank)
            for rank, (claim_id, score) in enumerate(ordered, start=1)
        ]

    def _rank_by_embedding(
        self, query: str, index: CandidateEvidenceIndex
    ) -> list[tuple[str, float]]:
        embedding_fn = self._embedding_fn
        if embedding_fn is None:
            return []

        missing: list[tuple[tuple[str, str], str]] = []
        for claim in index.claims:
            key = (index.library_hash, claim.id)
            if key not in self._claim_vectors:
                missing.append((key, claim.statement))

        texts = [query, *(statement for _, statement in missing)]
        vectors = list(embedding_fn.embed(texts))
        if not vectors:
            return []

        query_vector = vectors[0]
        for (key, _), vector in zip(missing, vectors[1:], strict=False):
            self._claim_vectors[key] = list(vector)

        ranked: list[tuple[str, float]] = []
        for claim in index.claims:
            vector = self._claim_vectors.get((index.library_hash, claim.id))
            if vector is None:
                continue
            similarity = _cosine_similarity(query_vector, vector)
            if similarity > 0.0:
                ranked.append((claim.id, similarity))

        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked

    def _apply_rrf(
        self,
        fused: dict[str, float],
        ranked: Sequence[tuple[str, float]],
        weight: float,
    ) -> None:
        for rank, (claim_id, _score) in enumerate(ranked, start=1):
            fused[claim_id] = fused.get(claim_id, 0.0) + weight / (
                self._rrf_k + rank
            )


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for left_value, right_value in zip(left, right, strict=True):
        dot += left_value * right_value
        left_norm += left_value * left_value
        right_norm += right_value * right_value
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return dot / (math.sqrt(left_norm) * math.sqrt(right_norm))


__all__ = ["BM25Index", "HybridRetriever", "tokenize"]
