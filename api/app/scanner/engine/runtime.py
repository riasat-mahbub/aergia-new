"""Production runtime assembly: builds Scanner2Pipeline from Settings with the trained local checkpoints."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from app.config import Settings
from app.scanner.engine.adjudication import GuardedAdjudicator
from app.scanner.engine.classifier import TrainedObligationClassifier
from app.scanner.engine.constraint_evaluator import DeterministicConstraintEvaluator
from app.scanner.engine.embeddings import configured_embedding_fn
from app.scanner.engine.pipeline import Scanner2Pipeline
from app.scanner.engine.retrieval import HybridRetriever
from app.scanner.engine.torch_inference import (
    CLASSIFIER_META,
    HEADS_FILE,
    CrossEncoderJudge,
    classifier_model_loader,
    load_classifier_metadata,
)

_RUNTIME_VERSION = "scanner2-runtime-v1"
_DIGEST_FILES = (CLASSIFIER_META, HEADS_FILE)
_DIGEST_LENGTH = 16


def artifact_digest(path: str | os.PathLike[str]) -> str:
    """Return a short sha256 over a checkpoint directory's metadata and heads.

    Contents are hashed in sorted file-name order. A missing directory (or a
    missing checkpoint file) yields an empty string instead of an error so a
    version string can always be assembled.
    """

    directory = Path(path)
    if not directory.is_dir():
        return ""

    hasher = hashlib.sha256()
    for name in sorted(_DIGEST_FILES):
        try:
            hasher.update((directory / name).read_bytes())
        except OSError:
            return ""
    return hasher.hexdigest()[:_DIGEST_LENGTH]


def _resolve_classifier_settings(settings: Settings) -> Settings:
    """Enable the local classifier when trained weights are present on disk.

    ``scanner2_classifier_model`` stays blank by default so a fresh checkout
    does not pretend to have weights. When the configured classifier directory
    holds readable metadata, point the model at that directory and pin the
    artifact digest as the revision so the version string tracks the weights.
    Unreadable metadata leaves the settings untouched and the classifier
    untrained.
    """

    if settings.scanner2_classifier_model:
        return settings
    try:
        load_classifier_metadata(settings.scanner2_classifier_dir)
    except Exception:
        return settings
    return settings.model_copy(
        update={
            "scanner2_classifier_model": "local:"
            + settings.scanner2_classifier_dir,
            "scanner2_classifier_revision": artifact_digest(
                settings.scanner2_classifier_dir
            )
            or "unknown00",
        }
    )


def _prefixed(overrides: Mapping[str, Any], prefix: str) -> dict[str, Any]:
    """Strip ``prefix`` from matching override keys."""

    return {
        key[len(prefix) :]: value
        for key, value in overrides.items()
        if key.startswith(prefix)
    }


def build_scanner2_pipeline(
    settings: Settings,
    *,
    device: str = "cpu",
    **factory_overrides: Any,
) -> Scanner2Pipeline:
    """Assemble the production pipeline from settings and local checkpoints.

    ``factory_overrides`` injects test doubles without model files. Keys are
    namespaced by component and the ``classifier_``/``judge_`` prefix is
    stripped before use:

    * ``classifier_model_loader`` replaces the descriptor-to-model loader.
    * ``classifier_*`` (for example ``classifier__heads_factory``) is forwarded
      to the classifier model factory.
    * ``judge_factory`` builds a judge-like object.
    * ``judge_*`` (for example ``judge__encoder_factory``) is forwarded to
      ``CrossEncoderJudge``.
    """

    classifier_settings = _resolve_classifier_settings(settings)
    classifier_overrides = _prefixed(factory_overrides, "classifier_")
    loader_override = classifier_overrides.pop("model_loader", None)
    if loader_override is None:
        classifier_loader: Callable[[Any], Any] = classifier_model_loader(
            classifier_settings.scanner2_classifier_dir,
            device=device,
            **classifier_overrides,
        )
    else:
        classifier_loader = loader_override
    classifier = TrainedObligationClassifier(
        classifier_settings, model_loader=classifier_loader
    )

    judge_overrides = _prefixed(factory_overrides, "judge_")
    judge_factory = judge_overrides.pop("factory", None)
    if judge_factory is not None:
        judge = judge_factory()
    else:
        judge = CrossEncoderJudge(
            settings.scanner2_nli_dir,
            device=device,
            confidence_floor=settings.scanner2_adjudication_confidence_floor,
            **judge_overrides,
        )

    try:
        embedding_fn = configured_embedding_fn(settings)
    except Exception:
        # Embedding weights are optional for construction; failure degrades the
        # retriever to BM25-only instead of blocking the pipeline.
        embedding_fn = None
    retriever = HybridRetriever(embedding_fn)

    adjudicator = GuardedAdjudicator(
        judge, confidence_floor=settings.scanner2_adjudication_confidence_floor
    )
    extractor_version = (
        f"scanner2-extractor-v1@"
        f"{artifact_digest(classifier_settings.scanner2_classifier_dir) or 'unknown00'}"
    )

    return Scanner2Pipeline(
        classifier,
        retriever,
        adjudicator,
        constraint_evaluator=DeterministicConstraintEvaluator(),
        top_k=settings.scanner2_top_k_claims,
        extractor_version=extractor_version,
    )


def scanner2_runtime_version(settings: Settings) -> str:
    """Return the runtime version string for the configured local artifacts."""

    classifier_digest = artifact_digest(settings.scanner2_classifier_dir)
    nli_digest = artifact_digest(settings.scanner2_nli_dir)
    embedding_revision = settings.scanner2_embedding_revision[:8]
    return (
        f"{_RUNTIME_VERSION};clf={classifier_digest};"
        f"nli={nli_digest};emb={embedding_revision}"
    )


__all__ = [
    "artifact_digest",
    "build_scanner2_pipeline",
    "scanner2_runtime_version",
]
