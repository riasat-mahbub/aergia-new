"""Real embedding backend for the scanner engine: pinned sentence-transformers adapter, lazy and lock-serialized."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any

from app.config import Settings


class SentenceTransformerEmbeddingFunction:
    """Pinned sentence-transformers adapter that loads its model on first use."""

    def __init__(
        self,
        model_name: str,
        revision: str = "",
        *,
        device: str | None = None,
    ) -> None:
        self._model_name = model_name
        self._revision = revision
        self._device = device
        self._model: Any | None = None
        self._lock = threading.Lock()

    @property
    def identity(self) -> str:
        return f"{self._model_name}@{self._revision or 'unpinned'}"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []

        model = self._ensure_model()
        vectors = model.encode(list(texts), convert_to_numpy=True)
        return [[float(value) for value in row] for row in vectors]

    def _ensure_model(self) -> Any:
        model = self._model
        if model is not None:
            return model

        with self._lock:
            if self._model is None:
                self._model = self._load_model()
            return self._model

    def _load_model(self) -> Any:
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as exc:  # pragma: no cover - depends on the local install
            raise RuntimeError(
                f"embedding model {self._model_name!r} is unavailable; "
                "it must be fetched and pinned before use"
            ) from exc

        try:
            return SentenceTransformer(
                self._model_name,
                revision=self._revision or None,
                device=self._device,
            )
        except Exception as exc:
            raise RuntimeError(
                f"embedding model {self._model_name!r} could not be loaded; "
                "it must be fetched and pinned before use"
            ) from exc


def configured_embedding_fn(
    settings: Settings,
) -> SentenceTransformerEmbeddingFunction | None:
    """Return the configured adapter, or ``None`` when no model is configured."""

    if not settings.scanner2_embedding_model:
        return None
    return SentenceTransformerEmbeddingFunction(
        settings.scanner2_embedding_model,
        settings.scanner2_embedding_revision,
    )


__all__ = [
    "SentenceTransformerEmbeddingFunction",
    "configured_embedding_fn",
]
