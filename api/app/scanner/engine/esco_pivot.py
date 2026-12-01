"""ESCO skill pivot: data-driven phrase-to-skill resolution with alias and embedding tiers."""

from __future__ import annotations

import json
import math
import os
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.scanner.engine.contracts import EmbeddingFunction, SkillPivot, SkillResolution

_EXACT_CONFIDENCE = 1.0
_SUBSET_CONFIDENCE = 0.8
_EDGE_PUNCTUATION = ".,;:!"


@dataclass(frozen=True, slots=True)
class SkillEntry:
    id: str
    label: str
    alt_labels: tuple[str, ...]


def load_skill_vocab(path: str | os.PathLike[str]) -> list[SkillEntry]:
    """Load and validate an ESCO-style skill vocabulary from a JSON file."""

    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)

    if not isinstance(payload, list):
        raise ValueError("skill vocabulary must be a JSON array")

    entries: list[SkillEntry] = []
    seen_ids: set[str] = set()

    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"skill vocabulary entry {index} must be an object")

        entry_id = item.get("id")
        if not isinstance(entry_id, str) or not entry_id:
            raise ValueError(f"skill vocabulary entry {index} has an invalid or missing 'id'")

        label = item.get("label")
        if not isinstance(label, str) or not label:
            raise ValueError(f"skill vocabulary entry {index} has an invalid or missing 'label'")

        alt_labels = item.get("alt_labels", [])
        if not isinstance(alt_labels, list) or any(
            not isinstance(alias, str) for alias in alt_labels
        ):
            raise ValueError(f"skill vocabulary entry {index} has invalid 'alt_labels'")

        if entry_id in seen_ids:
            continue
        seen_ids.add(entry_id)
        entries.append(
            SkillEntry(id=entry_id, label=label, alt_labels=tuple(alt_labels)),
        )

    return entries


def normalize_phrase(text: str) -> str:
    """Normalize a phrase for exact and token-set alias matching."""

    normalized = unicodedata.normalize("NFKC", text).casefold()
    collapsed = " ".join(normalized.split())
    return collapsed.strip(_EDGE_PUNCTUATION).strip()


def _phrase_field(phrase: object) -> str:
    if isinstance(phrase, str) and phrase:
        return phrase
    return " "


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0

    dot = 0.0
    left_squared = 0.0
    right_squared = 0.0

    for left_value, right_value in zip(left, right, strict=True):
        try:
            left_float = float(left_value)
            right_float = float(right_value)
        except (TypeError, ValueError):
            return 0.0
        dot += left_float * right_float
        left_squared += left_float * left_float
        right_squared += right_float * right_float

    if left_squared == 0.0 or right_squared == 0.0:
        return 0.0

    return dot / (math.sqrt(left_squared) * math.sqrt(right_squared))


class EscoPivot(SkillPivot):
    """Resolve free-text phrases to ESCO skills through a controlled vocabulary."""

    def __init__(
        self,
        entries: Sequence[SkillEntry],
        *,
        embedding_fn: EmbeddingFunction | None = None,
        embedding_threshold: float = 0.75,
        alias_vectors: Mapping[str, Sequence[float]] | None = None,
    ) -> None:
        self._embedding_fn = embedding_fn
        self._embedding_threshold = embedding_threshold
        self._alias_vectors = (
            dict(alias_vectors) if alias_vectors is not None else None
        )
        self._exact: dict[str, tuple[SkillEntry, str, float]] = {}
        self._subset: list[tuple[frozenset[str], SkillEntry, str]] = []
        self._alias_texts: list[str] = []
        self._alias_entries: dict[str, SkillEntry] = {}
        self._embedding_cache: dict[str, list[float]] = {}
        seen_aliases: set[str] = set()

        for entry in entries:
            for alias in (entry.label, *entry.alt_labels):
                if alias not in seen_aliases:
                    seen_aliases.add(alias)
                    self._alias_texts.append(alias)
                    self._alias_entries[alias] = entry

                normalized = normalize_phrase(alias)
                if not normalized:
                    continue

                self._exact.setdefault(
                    normalized,
                    (entry, alias, _EXACT_CONFIDENCE),
                )

                tokens = frozenset(normalized.split())
                if tokens:
                    self._subset.append((tokens, entry, alias))

    def resolve(self, phrase: str) -> SkillResolution:
        safe_phrase = _phrase_field(phrase)
        normalized = normalize_phrase(phrase) if isinstance(phrase, str) else ""

        if not normalized:
            return SkillResolution(phrase=safe_phrase, confidence=0.0)

        exact = self._exact.get(normalized)
        if exact is not None:
            entry, alias, confidence = exact
            return self._resolution(safe_phrase, entry, alias, confidence)

        phrase_tokens = frozenset(normalized.split())
        candidates = [
            candidate
            for candidate in self._subset
            if candidate[0] <= phrase_tokens
        ]
        if candidates:
            candidates.sort(
                key=lambda candidate: (
                    -len(candidate[0]),
                    candidate[2].casefold(),
                    candidate[2],
                ),
            )
            _tokens, entry, alias = candidates[0]
            return self._resolution(safe_phrase, entry, alias, _SUBSET_CONFIDENCE)

        if self._embedding_fn is not None:
            embedded = self._resolve_embedding(phrase)
            if embedded is not None:
                return embedded

        return SkillResolution(phrase=safe_phrase, confidence=0.0)

    def _resolution(
        self,
        phrase: str,
        entry: SkillEntry,
        alias: str,
        confidence: float,
    ) -> SkillResolution:
        return SkillResolution(
            phrase=phrase,
            esco_id=entry.id,
            esco_label=entry.label,
            confidence=confidence,
            matched_alias=alias,
        )

    def _resolve_embedding(self, phrase: str) -> SkillResolution | None:
        embedding_fn = self._embedding_fn
        if embedding_fn is None:
            return None

        if self._alias_vectors is not None:
            return self._resolve_alias_vectors(phrase, embedding_fn)

        missing = [
            text
            for text in (phrase, *self._alias_texts)
            if text not in self._embedding_cache
        ]
        if missing:
            vectors = embedding_fn.embed(missing)
            for text, vector in zip(missing, vectors, strict=False):
                self._embedding_cache[text] = vector

        phrase_vector = self._embedding_cache.get(phrase)
        if phrase_vector is None:
            return None

        best_similarity = 0.0
        best_entry: SkillEntry | None = None
        best_alias: str | None = None

        for alias in self._alias_texts:
            alias_vector = self._embedding_cache.get(alias)
            if alias_vector is None:
                continue
            similarity = _cosine_similarity(phrase_vector, alias_vector)
            if best_entry is None or similarity > best_similarity:
                best_similarity = similarity
                best_alias = alias
                best_entry = self._alias_entries.get(alias)

        if best_entry is None or best_alias is None:
            return None
        if best_similarity < self._embedding_threshold:
            return None

        confidence = round(min(max(best_similarity, 0.0), 1.0), 4)
        return self._resolution(phrase, best_entry, best_alias, confidence)

    def _resolve_alias_vectors(
        self,
        phrase: str,
        embedding_fn: EmbeddingFunction,
    ) -> SkillResolution | None:
        """Embed only the phrase and compare it with precomputed alias vectors."""

        try:
            vectors = embedding_fn.embed([phrase])
        except Exception:
            return None
        if not vectors:
            return None

        phrase_vector = vectors[0]
        if not phrase_vector:
            return None

        best_similarity = 0.0
        best_entry: SkillEntry | None = None
        best_alias: str | None = None

        for normalized_alias, alias_vector in self._alias_vectors.items():
            if len(alias_vector) != len(phrase_vector):
                continue
            if not any(alias_vector):
                continue

            match = self._exact.get(normalized_alias)
            if match is None:
                continue

            entry, alias, _confidence = match
            similarity = _cosine_similarity(phrase_vector, alias_vector)
            if best_entry is None or similarity > best_similarity:
                best_similarity = similarity
                best_entry = entry
                best_alias = alias

        if best_entry is None or best_alias is None:
            return None
        if best_similarity < self._embedding_threshold:
            return None

        confidence = round(min(max(best_similarity, 0.0), 1.0), 4)
        return self._resolution(phrase, best_entry, best_alias, confidence)


__all__ = [
    "EscoPivot",
    "SkillEntry",
    "load_skill_vocab",
    "normalize_phrase",
]
