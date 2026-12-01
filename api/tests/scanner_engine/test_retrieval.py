from collections.abc import Sequence

from app.scanner.engine.contracts import (
    CandidateEvidenceIndex,
    EvidenceClaim,
    EvidenceSourceInfo,
)
from app.scanner.engine.retrieval import BM25Index, HybridRetriever, tokenize


class MappedEmbedding:
    """Deterministic fake embedding function backed by a text-to-vector mapping."""

    def __init__(self, mapping: dict[str, list[float]]) -> None:
        self._mapping = mapping
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        batch = list(texts)
        self.calls.append(batch)
        return [self._mapping[text] for text in batch]


def _build_index(
    claims: Sequence[tuple[str, str]],
    *,
    library_hash: str = "library-hash-0001",
) -> CandidateEvidenceIndex:
    sources: list[EvidenceSourceInfo] = []
    evidence_claims: list[EvidenceClaim] = []
    for claim_id, statement in claims:
        source_id = f"source-{claim_id}"
        field_path = f"experience.rows[0].{claim_id}"
        sources.append(
            EvidenceSourceInfo(
                source_id=source_id,
                kind="experience",
                field_path=field_path,
                narrative_hash="hash0000",
            )
        )
        evidence_claims.append(
            EvidenceClaim(
                id=claim_id,
                source_id=source_id,
                statement=statement,
                excerpt=statement,
                excerpt_start=0,
                excerpt_end=len(statement),
                field_path=field_path,
            )
        )
    return CandidateEvidenceIndex(
        library_hash=library_hash,
        sources=sources,
        claims=evidence_claims,
    )


def test_tokenize_keeps_tech_tokens() -> None:
    assert tokenize("CI/CD") == ["ci/cd"]
    assert tokenize("C++ and Node.js") == ["c++", "and", "node.js"]
    assert tokenize("e2e testing") == ["e2e", "testing"]
    assert tokenize("C# / .NET / ASP.NET-Core") == ["c#", ".net", "asp.net-core"]
    assert tokenize("- / ...") == []


def test_tokenize_splits_plain_punctuation() -> None:
    tokens = tokenize("Built APIs, led teams!")

    assert tokens == ["built", "apis", "led", "teams"]
    assert all("," not in token and "!" not in token for token in tokens)


def test_tokenize_strips_trailing_sentence_dot() -> None:
    tokens = tokenize("Know Python.")

    assert "python" in tokens
    assert "python." not in tokens

    tokens = tokenize("Node.js and CI/CD.")

    assert "node.js" in tokens
    assert "ci/cd" in tokens


def test_bm25_ranks_exact_token_match_first() -> None:
    index = BM25Index(
        [("c1", "Built CI/CD pipelines"), ("c2", "Made coffee")]
    )

    results = index.search("CI/CD pipelines")

    assert len(results) == 1
    claim_id, score = results[0]
    assert claim_id == "c1"
    assert score > 0


def test_rrf_prefers_claim_supported_by_both_methods() -> None:
    index = _build_index(
        [
            ("a", "kubernetes deployment automation"),
            ("b", "coffee"),
        ]
    )
    embedding = MappedEmbedding(
        {
            "kubernetes coffee": [1.0, 0.0],
            "kubernetes deployment automation": [1.0, 0.0],
            "coffee": [0.0, 1.0],
        }
    )

    hits = HybridRetriever(embedding).retrieve(
        "kubernetes coffee", index, top_k=2
    )

    # BM25 ranks only "b" above "a" (a shorter doc with the rarer query term),
    # while the embedding ranks only "a". The claim supported by both wins.
    assert [hit.claim_id for hit in hits] == ["a", "b"]
    assert hits[0].score > hits[1].score


def test_top_k_respected_and_rank_fields() -> None:
    index = _build_index([(f"c{i}", f"python skill {i}") for i in range(1, 6)])

    hits = HybridRetriever().retrieve("python", index, top_k=3)

    assert len(hits) == 3
    assert [hit.rank for hit in hits] == [1, 2, 3]
    assert [hit.claim_id for hit in hits] == ["c1", "c2", "c3"]
    scores = [hit.score for hit in hits]
    assert scores == sorted(scores, reverse=True)


def test_embedding_vector_cache_reuse() -> None:
    embedding = MappedEmbedding(
        {
            "CI/CD": [1.0, 0.0],
            "Built CI/CD pipelines": [1.0, 0.0],
            "Made coffee": [0.0, 1.0],
        }
    )
    index = _build_index(
        [("c1", "Built CI/CD pipelines"), ("c2", "Made coffee")]
    )
    retriever = HybridRetriever(embedding)

    retriever.retrieve("CI/CD", index)
    first_batch = embedding.calls[0]
    assert len(first_batch) == 3  # query + both claim statements
    assert first_batch[0] == "CI/CD"

    retriever.retrieve("CI/CD", index)

    assert len(embedding.calls) == 2
    assert embedding.calls[1] == ["CI/CD"]


def test_empty_index_returns_empty() -> None:
    index = CandidateEvidenceIndex(
        library_hash="library-hash-0001", sources=[], claims=[]
    )
    embedding = MappedEmbedding({})

    assert HybridRetriever().retrieve("anything", index) == []
    assert HybridRetriever(embedding).retrieve("anything", index) == []
    assert embedding.calls == []
    assert BM25Index([]).search("anything") == []


def test_retriever_without_embeddings_uses_bm25_only() -> None:
    index = _build_index([("c1", "Built CI/CD pipelines")])

    hits = HybridRetriever().retrieve("ci/cd", index)

    assert len(hits) == 1
    assert hits[0].claim_id == "c1"
    assert hits[0].score > 0
    assert hits[0].rank == 1
