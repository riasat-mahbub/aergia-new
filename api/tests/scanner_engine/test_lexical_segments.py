from __future__ import annotations

from app.scanner.lexical import analyze_lexical_visibility
from app.scanner.results import LexicalVisibility
from app.scanner.engine.lexical_segments import candidate_facing_segments


def _texts(source: str) -> list[str]:
    return [segment.text for segment in candidate_facing_segments(source)]


def test_sections_included() -> None:
    source = "Requirements:\n- Experience with Python\n- Strong Docker knowledge\n"
    segments = candidate_facing_segments(source)

    assert [segment.text for segment in segments] == ["Experience with Python", "Strong Docker knowledge"]
    for segment in segments:
        assert source[segment.start : segment.end] == segment.text
        assert segment.section_hint == "qualifications"


def test_cue_sentences_outside_sections() -> None:
    source = (
        "Tech stack\n"
        "We are looking for engineers who ship reliable services.\n"
        "Our company was founded in 2010.\n"
    )

    assert _texts(source) == ["We are looking for engineers who ship reliable services."]


def test_benefits_section_excluded_unless_cue() -> None:
    source = (
        "Benefits\n"
        "- Free gym membership\n"
        "- You must have experience with Kubernetes\n"
    )

    assert _texts(source) == ["You must have experience with Kubernetes"]


def test_offsets_exact_and_deterministic() -> None:
    source = (
        "Qualifications\n"
        "- Familiarity with Python\n"
        "\n"
        "Responsibilities\n"
        "- Build APIs with Docker\n"
        "\n"
        "About us\n"
        "Our team values kindness.\n"
        "We are looking for thoughtful engineers.\n"
    )

    first = candidate_facing_segments(source)
    second = candidate_facing_segments(source)

    assert first == second
    for segment in first:
        assert source[segment.start : segment.end] == segment.text


def test_lexical_end_to_end() -> None:
    job = "Requirements:\n- Experience with Python and Docker.\n- Knowledge of Kubernetes.\n"
    cv = {
        "sections": [
            {
                "id": "work",
                "type": "experience",
                "data": [{"id": "role", "description": "Built Python APIs in Docker."}],
            }
        ]
    }

    result = analyze_lexical_visibility(job, cv)

    assert result.terms
    assert {term.term for term in result.terms} >= {"Python", "Docker", "Kubernetes"}
    assert all(isinstance(term.visibility, LexicalVisibility) for term in result.terms)
    assert any(term.visibility is LexicalVisibility.EXACT for term in result.terms)
