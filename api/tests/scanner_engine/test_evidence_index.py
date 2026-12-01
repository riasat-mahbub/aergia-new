from app.scanner.engine.contracts import CandidateEvidenceIndex
from app.scanner.engine.evidence_index import (
    build_evidence_index,
    flatten_narrative,
    library_content_hash,
    split_sentences,
)


def test_flatten_narrative_variants() -> None:
    assert flatten_narrative("hello   ") == "hello"
    assert flatten_narrative(["one", "two"]) == "one\ntwo"
    assert flatten_narrative([{"text": "alpha"}, {"content": "beta"}]) == "alpha\nbeta"
    assert flatten_narrative({"content": "gamma"}) == "gamma"
    assert flatten_narrative({"unexpected": "ignored"}) == ""
    assert flatten_narrative(None) == ""
    assert flatten_narrative([["a"], ["b", ["c"]]]) == "a\nb\nc"


def test_split_sentences_offsets_exact() -> None:
    text = "Summary line.\n- Built a thing. Led a team.\nThird line"

    sentences = split_sentences(text)

    assert [sentence for sentence, _, _ in sentences] == [
        "Summary line.",
        "Built a thing.",
        "Led a team.",
        "Third line",
    ]
    for sentence, start, end in sentences:
        assert text[start:end] == sentence


def test_split_sentences_bullet_marker_stripped() -> None:
    text = "- Built a thing."

    sentences = split_sentences(text)

    assert len(sentences) == 1
    sentence, start, end = sentences[0]
    assert sentence == "Built a thing."
    assert text[start] == "B"
    assert start == 2
    assert text[start:end] == sentence


def test_build_index_claims_quote_anchored() -> None:
    entries = [
        {
            "id": "entry-1",
            "kind": "experience",
            "payload": [{"description": "Built APIs. Led a team."}],
        }
    ]

    result = build_evidence_index(entries)

    assert len(result.index.claims) == 2
    for claim in result.index.claims:
        assert claim.excerpt == claim.statement
        assert claim.entry_id == "entry-1"
        assert claim.row_index == 0
        assert claim.field_path == "experience.rows[0].description"
        assert claim.section_hint == "experience"
    assert [claim.statement for claim in result.index.claims] == [
        "Built APIs.",
        "Led a team.",
    ]


def test_build_index_identity_and_facts() -> None:
    entries = [
        {
            "id": "entry-1",
            "kind": "experience",
            "payload": [
                {
                    "title": "Senior Engineer",
                    "company": "Acme",
                    "tech_stack": ["Python", "PostgreSQL"],
                    "description": "Built services.",
                }
            ],
        }
    ]

    result = build_evidence_index(entries)

    assert len(result.index.sources) == 1
    source = result.index.sources[0]
    assert source.identity == {"company": "Acme", "title": "Senior Engineer"}
    assert "tech_stack" not in source.identity
    facts = {fact.key: fact.value for fact in source.facts}
    assert facts == {"tech_stack": "Python, PostgreSQL"}


def test_build_index_deterministic() -> None:
    entries = [
        {
            "id": "entry-1",
            "kind": "project",
            "payload": [{"description": "Built APIs. Led a team.", "tech_stack": ["Python"]}],
        }
    ]

    first = build_evidence_index(entries)
    second = build_evidence_index(entries)

    assert first.index.library_hash == second.index.library_hash
    assert [claim.id for claim in first.index.claims] == [claim.id for claim in second.index.claims]


def test_build_index_respects_limits() -> None:
    entries = [
        {
            "id": "entry-1",
            "kind": "experience",
            "payload": [{"description": "One. Two.", "summary": "Three."}],
        }
    ]

    source_limited = build_evidence_index(entries, max_sources=1)
    assert len(source_limited.index.sources) == 1
    assert any(warning.startswith("source_limit:") for warning in source_limited.warnings)

    claim_limited = build_evidence_index(entries, max_claims=1)
    assert len(claim_limited.index.claims) == 1
    assert any(warning.startswith("claim_limit:") for warning in claim_limited.warnings)


def test_empty_entries() -> None:
    result = build_evidence_index([])

    assert isinstance(result.index, CandidateEvidenceIndex)
    assert result.index.library_hash == library_content_hash([])
    assert result.index.sources == []
    assert result.index.claims == []
    assert result.warnings == []


def test_rich_text_list_payload() -> None:
    entries = [
        {
            "id": "entry-1",
            "kind": "experience",
            "payload": [
                {
                    "description": [
                        {"text": "Built APIs."},
                        {"content": "Led a team."},
                    ]
                }
            ],
        }
    ]

    result = build_evidence_index(entries)

    assert len(result.index.claims) == 2
    for claim in result.index.claims:
        assert claim.excerpt == claim.statement
        assert claim.excerpt_start >= 0
        assert claim.excerpt_end > claim.excerpt_start
