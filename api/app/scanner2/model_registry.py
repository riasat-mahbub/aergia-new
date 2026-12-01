"""Pinned-model registry and version strings for scanner2 tiers."""

from __future__ import annotations

from app.config import Settings
from app.scanner2.contracts import ModelDescriptor


def classifier_descriptor(settings: Settings) -> ModelDescriptor | None:
    """Return the obligation-classifier descriptor, or ``None`` before training.

    An empty ``scanner2_classifier_model`` means no trained weights exist yet.
    """
    if not settings.scanner2_classifier_model:
        return None
    return ModelDescriptor(
        name=settings.scanner2_classifier_model,
        revision=settings.scanner2_classifier_revision or "unknown",
        kind="classifier",
    )


def embedding_descriptor(settings: Settings) -> ModelDescriptor | None:
    """Return the embedding descriptor, or ``None`` when no model is configured."""
    if not settings.scanner2_embedding_model:
        return None
    return ModelDescriptor(
        name=settings.scanner2_embedding_model,
        revision=settings.scanner2_embedding_revision or "unknown",
        kind="embedding",
    )


def nli_descriptor(settings: Settings) -> ModelDescriptor:
    """Return the always-present NLI adjudication descriptor."""
    return ModelDescriptor(
        name=settings.scanner2_nli_model,
        revision=settings.scanner2_nli_revision,
        kind="nli",
    )


def active_descriptors(settings: Settings) -> list[ModelDescriptor]:
    """Return descriptors for the tiers in use, ordered classifier, embedding, NLI.

    Classifier and embedding descriptors are omitted while unconfigured; the NLI
    descriptor is unconditional.
    """
    descriptors = [classifier_descriptor(settings), embedding_descriptor(settings)]
    return [descriptor for descriptor in descriptors if descriptor is not None] + [
        nli_descriptor(settings)
    ]


def scanner2_version_string(settings: Settings) -> str:
    """Return the stable scanner2 version string used for freshness invalidation.

    Exact format (binding):

        scanner2-v1;mode=<off|shadow|on>;clf=<segment>;emb=<segment>;nli=<model>@<revision>;k=<top_k>

    The ``clf`` segment is ``<model>@<revision>`` when ``scanner2_classifier_model``
    is set, using the full revision; a blank revision falls back to the literal
    ``untrained``. With no classifier model the segment is ``untrained``.
    The ``emb`` segment follows the same rule: ``<model>@<revision>`` with a
    blank revision falling back to ``unpinned``, or ``unpinned`` alone when no
    embedding model is configured. The ``nli`` segment always carries the full
    configured revision.
    """
    classifier = "untrained"
    if settings.scanner2_classifier_model:
        revision = settings.scanner2_classifier_revision or "untrained"
        classifier = f"{settings.scanner2_classifier_model}@{revision}"

    embedding = "unpinned"
    if settings.scanner2_embedding_model:
        revision = settings.scanner2_embedding_revision or "unpinned"
        embedding = f"{settings.scanner2_embedding_model}@{revision}"

    nli = f"{settings.scanner2_nli_model}@{settings.scanner2_nli_revision}"

    return (
        f"scanner2-v1;mode={settings.scanner2_mode};clf={classifier};"
        f"emb={embedding};nli={nli};k={settings.scanner2_top_k_claims}"
    )


__all__ = [
    "active_descriptors",
    "classifier_descriptor",
    "embedding_descriptor",
    "nli_descriptor",
    "scanner2_version_string",
]
