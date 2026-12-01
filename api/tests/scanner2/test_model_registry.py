from app.config import Settings
from app.scanner2.model_registry import (
    active_descriptors,
    classifier_descriptor,
    embedding_descriptor,
    nli_descriptor,
    scanner2_version_string,
)


def test_default_settings_off() -> None:
    settings = Settings()

    assert settings.scanner2_mode == "off"
    assert settings.scanner2_top_k_claims == 3
    assert settings.scanner2_classifier_model == ""


def test_classifier_descriptor_none_until_trained() -> None:
    settings = Settings()

    assert classifier_descriptor(settings) is None

    descriptors = active_descriptors(settings)
    kinds = [descriptor.kind for descriptor in descriptors]

    assert kinds.count("classifier") == 0
    assert kinds.count("nli") == 1
    assert kinds == ["embedding", "nli"]


def test_classifier_descriptor_when_configured() -> None:
    settings = Settings(
        scanner2_classifier_model="test/clf",
        scanner2_classifier_revision="abc1234",
    )

    descriptor = classifier_descriptor(settings)

    assert descriptor is not None
    assert descriptor.kind == "classifier"
    assert descriptor.name == "test/clf"
    assert descriptor.revision == "abc1234"
    assert [item.kind for item in active_descriptors(settings)] == [
        "classifier",
        "embedding",
        "nli",
    ]


def test_nli_descriptor_uses_scanner2_settings() -> None:
    settings = Settings()

    descriptor = nli_descriptor(settings)

    assert descriptor.name == "cross-encoder/nli-deberta-v3-small"
    assert descriptor.revision == settings.scanner2_nli_revision
    assert descriptor.kind == "nli"


def test_version_string_changes_with_mode() -> None:
    off = scanner2_version_string(Settings(scanner2_mode="off"))
    shadow = scanner2_version_string(Settings(scanner2_mode="shadow"))

    assert off != shadow
    assert "scanner2-v1" in off
    assert "scanner2-v1" in shadow


def test_version_string_untrained_marker() -> None:
    version = scanner2_version_string(Settings())

    assert "clf=untrained" in version


def test_embedding_descriptor_pinned_revision() -> None:
    settings = Settings()

    descriptor = embedding_descriptor(settings)

    assert descriptor is not None
    assert descriptor.kind == "embedding"
    assert descriptor.name == "BAAI/bge-small-en-v1.5"
    assert descriptor.revision == "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    assert (
        "emb=BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
        in scanner2_version_string(settings)
    )
