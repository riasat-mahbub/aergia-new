"""Tests for the scanner2 embedding adapter and precomputed alias-vector tier."""

from __future__ import annotations

import sys
import types
from collections.abc import Sequence

import pytest

from app.config import Settings
from app.scanner.engine.contracts import EmbeddingFunction
from app.scanner.engine.embeddings import (
    SentenceTransformerEmbeddingFunction,
    configured_embedding_fn,
)
from app.scanner.engine.esco_pivot import EscoPivot, SkillEntry


class _ExplodingSentenceTransformer:
    def __init__(self, *args: object, **kwargs: object) -> None:
        raise OSError("model not fetched")


def _install_exploding_module(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("sentence_transformers")
    module.SentenceTransformer = _ExplodingSentenceTransformer  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", module)


class _FixedVectorEmbedding:
    def __init__(self, vector: Sequence[float]) -> None:
        self.vector = list(vector)
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [list(self.vector) for _ in texts]


class _EmptyEmbedding:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return []


def _entries() -> list[SkillEntry]:
    return [
        SkillEntry(id="esco:S1", label="Docker", alt_labels=("docker",)),
        SkillEntry(id="esco:S2", label="Loom weaving", alt_labels=("loom weaving",)),
    ]


def test_configured_embedding_fn_none_when_unset() -> None:
    settings = Settings(scanner2_embedding_model="")

    assert configured_embedding_fn(settings) is None


def test_configured_embedding_fn_identity() -> None:
    settings = Settings(
        scanner2_embedding_model="BAAI/bge-small-en-v1.5",
        scanner2_embedding_revision="",
    )

    embedding_fn = configured_embedding_fn(settings)

    assert isinstance(embedding_fn, SentenceTransformerEmbeddingFunction)
    assert isinstance(embedding_fn, EmbeddingFunction)
    assert embedding_fn.identity == "BAAI/bge-small-en-v1.5@unpinned"


def test_embed_lazy_failure_raises_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_exploding_module(monkeypatch)
    embedding_fn = SentenceTransformerEmbeddingFunction("some/pinned-model")

    with pytest.raises(RuntimeError, match="some/pinned-model"):
        embedding_fn.embed(["x"])


def test_embed_empty_input(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_exploding_module(monkeypatch)
    embedding_fn = SentenceTransformerEmbeddingFunction("some/pinned-model")

    assert embedding_fn.embed([]) == []


def test_pivot_alias_vectors_tier() -> None:
    phrase = "software containerization tools"
    embedding_fn = _FixedVectorEmbedding([1.0, 0.0])
    pivot = EscoPivot(
        _entries(),
        embedding_fn=embedding_fn,
        alias_vectors={
            "docker": [1.0, 0.0],
            "loom weaving": [0.0, 1.0],
        },
    )

    resolution = pivot.resolve(phrase)

    assert resolution.esco_id == "esco:S1"
    assert resolution.esco_label == "Docker"
    assert resolution.matched_alias == "Docker"
    assert resolution.confidence == 1.0
    assert embedding_fn.calls == [[phrase]]


def test_pivot_alias_vectors_never_raises() -> None:
    phrase = "software containerization tools"
    embedding_fn = _EmptyEmbedding()
    pivot = EscoPivot(
        _entries(),
        embedding_fn=embedding_fn,
        alias_vectors={"docker": [1.0, 0.0]},
    )

    resolution = pivot.resolve(phrase)

    assert resolution.esco_id is None
    assert resolution.esco_label is None
    assert resolution.confidence == 0.0
    assert embedding_fn.calls == [[phrase]]


def test_pivot_without_alias_vectors_unchanged() -> None:
    pivot = EscoPivot([SkillEntry(id="esco:S1", label="Kubernetes", alt_labels=("k8s",))])

    resolution = pivot.resolve("k8s")

    assert resolution.esco_id == "esco:S1"
    assert resolution.esco_label == "Kubernetes"
    assert resolution.matched_alias == "k8s"
    assert resolution.confidence == 1.0
