import json
from pathlib import Path

import pytest

from app.scanner.engine.contracts import SkillPivot
from app.scanner.engine.esco_pivot import (
    EscoPivot,
    load_skill_vocab,
    normalize_phrase,
)

FIXTURE = Path(__file__).parent / "fixtures" / "esco_skills.json"


def _pivot() -> EscoPivot:
    return EscoPivot(load_skill_vocab(FIXTURE))


class _FakeEmbedding:
    """Align the probe phrase with the Docker label; every other alias is orthogonal."""

    phrase = "container tooling"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [
            [1.0, 0.0] if text in {self.phrase, "Docker"} else [0.0, 1.0]
            for text in texts
        ]


def test_load_skill_vocab_valid() -> None:
    entries = load_skill_vocab(FIXTURE)

    assert len(entries) >= 10
    assert len({entry.id for entry in entries}) == len(entries)
    assert all(entry.id and entry.label for entry in entries)
    assert all(isinstance(entry.alt_labels, tuple) for entry in entries)


def test_load_skill_vocab_rejects_malformed(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text(
        json.dumps(
            [
                {"id": "esco:S1_1", "label": "Valid"},
                {"id": "esco:S2_1"},
            ],
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="entry 1"):
        load_skill_vocab(path)


def test_resolve_exact_alias() -> None:
    pivot = _pivot()

    resolution = pivot.resolve("k8s")

    assert isinstance(pivot, SkillPivot)
    assert resolution.esco_id == "esco:S1425023_1"
    assert resolution.esco_label == "Kubernetes"
    assert resolution.confidence == 1.0
    assert resolution.matched_alias == "k8s"


def test_resolve_case_and_unicode_insensitive() -> None:
    pivot = _pivot()

    upper = pivot.resolve("  K8S ")
    title = pivot.resolve("Kubernetes")
    fullwidth = pivot.resolve("Ｋ８Ｓ")

    assert upper.esco_id == "esco:S1425023_1"
    assert title.esco_id == upper.esco_id
    assert fullwidth.esco_id == upper.esco_id


def test_resolve_token_subset() -> None:
    pivot = _pivot()
    phrase = "experience with container orchestration platform"
    alias = "container orchestration platform"

    phrase_tokens = set(normalize_phrase(phrase).split())
    alias_tokens = set(normalize_phrase(alias).split())
    assert alias_tokens < phrase_tokens

    resolution = pivot.resolve(phrase)

    assert resolution.esco_id == "esco:S1425023_1"
    assert resolution.esco_label == "Kubernetes"
    assert resolution.confidence == 0.8
    assert resolution.matched_alias == alias


def test_resolve_no_match_without_embedding() -> None:
    resolution = _pivot().resolve("loom weaving")

    assert resolution.esco_id is None
    assert resolution.esco_label is None
    assert resolution.confidence == 0.0


def test_resolve_embedding_fallback() -> None:
    embedding = _FakeEmbedding()
    pivot = EscoPivot(load_skill_vocab(FIXTURE), embedding_fn=embedding)

    resolution = pivot.resolve(embedding.phrase)

    assert resolution.esco_id == "esco:S1653731_1"
    assert resolution.esco_label == "Docker"
    assert resolution.matched_alias == "Docker"
    assert resolution.confidence == 1.0
    assert embedding.calls


def test_resolve_never_raises() -> None:
    pivot = _pivot()

    empty = pivot.resolve("")
    punctuation = pivot.resolve("!!!")

    assert empty.esco_id is None
    assert empty.confidence == 0.0
    assert punctuation.esco_id is None
    assert punctuation.confidence == 0.0
