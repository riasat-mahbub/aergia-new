import importlib.util
import json
import sys
from pathlib import Path

from app.scanner.engine.contracts import (
    CandidateEvidenceIndex,
    EvidenceClaim,
    EvidenceSourceInfo,
    RetrievalHit,
)

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build_pairs = _load_script("build_adjudication_pairs")
validate_labels = _load_script("validate_adjudication_labels")


class StubRetriever:
    """Return fixed claim ids in rank order, ignoring the query."""

    def __init__(self, claim_ids: list[str]) -> None:
        self._claim_ids = claim_ids

    def retrieve(
        self,
        query: str,
        index: CandidateEvidenceIndex,
        *,
        top_k: int = 3,
    ) -> list[RetrievalHit]:
        del query, index
        return [
            RetrievalHit(claim_id=claim_id, score=1.0, rank=rank)
            for rank, claim_id in enumerate(self._claim_ids[:top_k], start=1)
        ]


def _write_labels(path: Path, items: list[dict[str, object]]) -> Path:
    path.write_text(
        json.dumps({"version": "scanner2-corpus-v1", "items": items}),
        encoding="utf-8",
    )
    return path


def _span(text: str) -> dict[str, object]:
    return {
        "text": text,
        "start": 0,
        "end": len(text),
        "confidence": 0.9,
    }


def _index(statements: list[str]) -> CandidateEvidenceIndex:
    source = EvidenceSourceInfo(
        source_id="src:test",
        kind="library",
        field_path="library.rows[0].description",
        narrative_hash="a" * 64,
    )
    claims = [
        EvidenceClaim(
            id=f"claim-{index + 1}",
            source_id=source.source_id,
            corpus="library",
            statement=statement,
            excerpt=statement,
            excerpt_start=0,
            excerpt_end=len(statement),
            field_path=source.field_path,
            section_hint="library",
        )
        for index, statement in enumerate(statements)
    ]
    return CandidateEvidenceIndex(
        library_hash="b" * 64,
        sources=[source],
        claims=claims,
    )


def _pair_item(evidence: str) -> dict[str, object]:
    return {
        "id": "pair-R-0001",
        "hypothesis": "The candidate has demonstrated experience with Docker.",
        "evidence": evidence,
        "claim_id": "claim-1",
        "corpus": "library",
        "origin": {"sentence_id": "jd-0001", "span_text": "Docker"},
    }


def test_real_pairs_quote_anchored(tmp_path: Path) -> None:
    labels = _write_labels(
        tmp_path / "labels.json",
        [
            {
                "id": "jd-0001",
                "candidate_facing": True,
                "concept_spans": [_span("Docker"), _span("Kubernetes")],
            },
            {
                "id": "jd-0002",
                "candidate_facing": False,
                "concept_spans": [_span("ignored")],
            },
            {
                "id": "jd-0003",
                "candidate_facing": True,
                "concept_spans": [],
            },
        ],
    )
    statements = [
        "Implemented Docker in a production system.",
        "Ran Kubernetes clusters for multiple teams.",
    ]
    index = _index(statements)
    retriever = StubRetriever(["claim-1", "claim-2"])

    spans = build_pairs.load_obligation_spans(labels)
    pairs = build_pairs.build_real_pairs(spans, index, retriever, top_k=2)

    assert [span.text for span in spans] == ["Docker", "Kubernetes"]
    assert len(pairs) == 4
    assert [pair["id"] for pair in pairs] == [
        "pair-R-0001",
        "pair-R-0002",
        "pair-R-0003",
        "pair-R-0004",
    ]

    claim_by_id = {claim.id: claim for claim in index.claims}
    for pair in pairs:
        claim = claim_by_id[pair["claim_id"]]
        assert pair["evidence"] == claim.statement
        assert pair["corpus"] == claim.corpus
        assert pair["origin"]["span_text"] in pair["hypothesis"]
        assert pair["origin"]["sentence_id"] in {"jd-0001"}


def test_synth_tasks_cycle(tmp_path: Path) -> None:
    labels = _write_labels(
        tmp_path / "labels.json",
        [
            {
                "id": "jd-0001",
                "candidate_facing": True,
                "concept_spans": [_span("Docker"), _span("Kubernetes"), _span("Python")],
            }
        ],
    )

    spans = build_pairs.load_obligation_spans(labels)
    tasks = build_pairs.build_synth_tasks(spans, max_tasks=12)

    assert [task["id"] for task in tasks] == [
        f"pair-S-{index:04d}" for index in range(1, 13)
    ]
    assert [task["target_status"] for task in tasks] == [
        build_pairs.STATUS_CYCLE[index % len(build_pairs.STATUS_CYCLE)]
        for index in range(12)
    ]
    assert [task["hypothesis"] for task in tasks] == [
        build_pairs.hypothesis_for_span(spans[index % len(spans)].text)
        for index in range(12)
    ]


def test_validator_accepts_good_verdict() -> None:
    evidence = "Implemented Docker in a production system."
    accepted, report = validate_labels.validate_labels(
        [
            {
                "id": "pair-R-0001",
                "gold_status": "supported",
                "gold_quote": "Implemented Docker",
            }
        ],
        [_pair_item(evidence)],
    )

    assert report == {"total": 1, "accepted": 1, "rejected": 0, "errors": {}}
    assert len(accepted) == 1
    assert accepted[0]["id"] == "pair-R-0001"
    assert accepted[0]["hypothesis"] == "The candidate has demonstrated experience with Docker."
    assert accepted[0]["evidence"] == evidence
    assert accepted[0]["gold_status"] == "supported"
    assert accepted[0]["gold_quote"] == "Implemented Docker"


def test_validator_rejects_fabricated_quote() -> None:
    accepted, report = validate_labels.validate_labels(
        [
            {
                "id": "pair-R-0001",
                "gold_status": "supported",
                "gold_quote": "Ran Kubernetes clusters",
            }
        ],
        [_pair_item("Implemented Docker in a production system.")],
    )

    assert accepted == []
    assert report["accepted"] == 0
    assert report["rejected"] == 1
    assert report["errors"] == {"quote_not_found": 1}


def test_validator_rejects_bad_status() -> None:
    accepted, report = validate_labels.validate_labels(
        [
            {
                "id": "pair-R-0001",
                "gold_status": "maybe",
                "gold_quote": "Implemented Docker",
            }
        ],
        [_pair_item("Implemented Docker in a production system.")],
    )

    assert accepted == []
    assert report["rejected"] == 1
    assert report["errors"] == {"invalid_status": 1}


def test_validator_negative_needs_no_quote() -> None:
    accepted, report = validate_labels.validate_labels(
        [
            {
                "id": "pair-R-0001",
                "gold_status": "not_evidenced",
                "gold_quote": None,
            }
        ],
        [_pair_item("Implemented Docker in a production system.")],
    )

    assert report["accepted"] == 1
    assert report["rejected"] == 0
    assert report["errors"] == {}
    assert accepted[0]["gold_status"] == "not_evidenced"
    assert accepted[0]["gold_quote"] is None
