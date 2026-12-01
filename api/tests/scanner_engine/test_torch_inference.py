"""CPU-only tests for the torch inference adapters, using injected stubs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch

from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import EvidenceStatus
from app.scanner.engine.judges import Judgment
from app.scanner.engine.contracts import ModelDescriptor, SentenceUnit
from app.scanner.engine.torch_inference import (
    CrossEncoderJudge,
    TrainedObligationModel,
    classifier_model_loader,
    load_classifier_metadata,
)

_CLASSIFIER_LABELS: dict[str, list[str]] = {
    "facing": ["false", "true"],
    "importance": ["required", "preferred", "unknown"],
    "family": [
        "technical_skill",
        "experience",
        "education",
        "certification",
        "responsibility",
        "behavioral",
        "language",
        "eligibility",
        "other",
        "benefit",
        "company_info",
        "process",
    ],
    "span": ["O", "B", "I"],
}

_JUDGE_LABELS = [
    "supported",
    "partial",
    "conflicting",
    "not_evidenced",
    "unverifiable",
]


def _write_metadata(directory: Path, *, judge: bool = False) -> None:
    labels: object = _JUDGE_LABELS if judge else _CLASSIFIER_LABELS
    (directory / "metadata.json").write_text(
        json.dumps({"labels": labels}), encoding="utf-8"
    )


class _FakeTokenizer:
    """Whitespace tokenizer that reports real character offsets."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, dict[str, Any]]] = []

    def __call__(
        self,
        text: str,
        second: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.calls.append((text, second, dict(kwargs)))
        first = self._tokenize(text)
        if second is None:
            tokens = [(0, 0), *first, (0, 0)]
            token_types = [0] * len(tokens)
        else:
            second_tokens = self._tokenize(second)
            tokens = [(0, 0), *first, (0, 0), *second_tokens, (0, 0)]
            token_types = [0] * (len(first) + 2) + [1] * (len(second_tokens) + 1)

        max_length = kwargs.get("max_length")
        if kwargs.get("truncation") and max_length is not None and len(tokens) > max_length:
            tokens = tokens[:max_length]
            token_types = token_types[:max_length]

        return {
            "input_ids": torch.tensor([[index + 1 for index in range(len(tokens))]]),
            "attention_mask": torch.ones((1, len(tokens)), dtype=torch.long),
            "token_type_ids": torch.tensor([token_types], dtype=torch.long),
            "offset_mapping": [tokens],
        }

    @staticmethod
    def _tokenize(text: str) -> list[tuple[int, int]]:
        return [
            (match.start(), match.end()) for match in re.finditer(r"\S+", text)
        ]


class _FakeEncoder:
    def __init__(self, hidden_size: int = 8) -> None:
        self.hidden_size = hidden_size
        self.calls: list[int] = []

    def to(self, device: str) -> _FakeEncoder:
        return self

    def eval(self) -> _FakeEncoder:
        return self

    def __call__(
        self,
        input_ids: torch.Tensor | None = None,
        attention_mask: torch.Tensor | None = None,
        token_type_ids: torch.Tensor | None = None,
        **kwargs: Any,
    ) -> SimpleNamespace:
        sequence = int(input_ids.shape[-1]) if input_ids is not None else 1
        base = torch.arange(sequence, dtype=torch.float32).reshape(1, sequence, 1)
        hidden = base.repeat(1, 1, self.hidden_size)
        self.calls.append(sequence)
        return SimpleNamespace(last_hidden_state=hidden)


class _FakeClassifierHeads:
    def __init__(
        self,
        *,
        facing_probs: tuple[float, float] = (0.03, 0.97),
        importance_index: int = 0,
        family_index: int = 0,
        span_token_labels: list[int] | None = None,
    ) -> None:
        self.facing_logits = torch.log(torch.tensor(facing_probs, dtype=torch.float32))
        self.importance_index = importance_index
        self.family_index = family_index
        self.span_token_labels = span_token_labels

    def __call__(
        self,
        hidden: torch.Tensor,
        *,
        attention_mask: torch.Tensor | None = None,
        pooled: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        sequence = int(hidden.shape[1])
        importance = torch.zeros((1, 3))
        importance[0, self.importance_index] = 10.0
        family = torch.zeros((1, len(_CLASSIFIER_LABELS["family"])))
        family[0, self.family_index] = 10.0
        span = torch.zeros((sequence, 3))
        labels = self.span_token_labels or []
        for index in range(min(sequence, len(labels))):
            span[index, labels[index]] = 10.0
        return {
            "facing": self.facing_logits.unsqueeze(0),
            "importance": importance,
            "family": family,
            "span": span,
        }


class _FakeJudgeHeads:
    def __init__(self, probabilities: list[float]) -> None:
        self.logits = torch.log(torch.tensor(probabilities, dtype=torch.float32))

    def __call__(
        self,
        hidden: torch.Tensor,
        *,
        attention_mask: torch.Tensor | None = None,
        pooled: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        return {"logits": self.logits.unsqueeze(0)}


def _classifier(
    model_dir: Path,
    *,
    facing_probs: tuple[float, float] = (0.03, 0.97),
    span_token_labels: list[int] | None = None,
    importance_index: int = 0,
    family_index: int = 0,
) -> tuple[TrainedObligationModel, _FakeTokenizer]:
    _write_metadata(model_dir)
    tokenizer = _FakeTokenizer()
    model = TrainedObligationModel(
        model_dir,
        _tokenizer_factory=lambda _directory: tokenizer,
        _encoder_factory=lambda _directory: _FakeEncoder(),
        _heads_factory=lambda _directory: _FakeClassifierHeads(
            facing_probs=facing_probs,
            importance_index=importance_index,
            family_index=family_index,
            span_token_labels=span_token_labels,
        ),
    )
    return model, tokenizer


def _judge(
    model_dir: Path, probabilities: list[float]
) -> tuple[CrossEncoderJudge, _FakeEncoder]:
    _write_metadata(model_dir, judge=True)
    encoder = _FakeEncoder()
    judge = CrossEncoderJudge(
        model_dir,
        _tokenizer_factory=lambda _directory: _FakeTokenizer(),
        _encoder_factory=lambda _directory: encoder,
        _heads_factory=lambda _directory: _FakeJudgeHeads(probabilities),
    )
    return judge, encoder


def test_load_metadata_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError) as excinfo:
        load_classifier_metadata(tmp_path)

    assert str(tmp_path) in str(excinfo.value)


def test_supported_verdict_with_quote(tmp_path: Path) -> None:
    premise = "The candidate built Python services."
    judge, _encoder = _judge(tmp_path, [0.97, 0.01, 0.01, 0.005, 0.005])

    result = judge.assess(premise, "The candidate has built Python services.")

    assert result == Judgment(EvidenceStatus.SUPPORTED, premise)


def test_abstention_below_floor(tmp_path: Path) -> None:
    judge, _encoder = _judge(tmp_path, [0.5, 0.2, 0.1, 0.1, 0.1])

    result = judge.assess("Evidence sentence.", "Hypothesis.")

    assert result == Judgment(EvidenceStatus.UNVERIFIABLE, None)


def test_negative_statuses_quote_none(tmp_path: Path) -> None:
    judge, _encoder = _judge(tmp_path, [0.01, 0.01, 0.01, 0.96, 0.01])

    result = judge.assess("Evidence sentence.", "Hypothesis.")

    assert result == Judgment(EvidenceStatus.NOT_EVIDENCED, None)


def test_bio_decode_to_spans(tmp_path: Path) -> None:
    text = "Built Python and Docker services"
    model, _tokenizer = _classifier(
        tmp_path,
        span_token_labels=[0, 0, 1, 0, 1, 0, 0],
    )
    sentence = SentenceUnit(text=text, start=100, end=100 + len(text))
    source = "x" * sentence.start + text

    (classification,) = model.classify([sentence])

    assert [(span.text, span.start, span.end) for span in classification.concept_spans] == [
        ("Python", 106, 112),
        ("Docker", 117, 123),
    ]
    assert all(
        span.text == source[span.start : span.end]
        for span in classification.concept_spans
    )
    assert all(0.0 < span.confidence <= 1.0 for span in classification.concept_spans)


def test_span_offsets_are_absolute(tmp_path: Path) -> None:
    from app.scanner.engine.validators import validate_classification

    text = "Built Python services"
    sentence = SentenceUnit(text=text, start=500, end=500 + len(text))
    source = "x" * sentence.start + text
    model, _tokenizer = _classifier(
        tmp_path,
        span_token_labels=[0, 0, 1, 0, 0],
    )

    (classification,) = model.classify([sentence])

    assert [(span.text, span.start, span.end) for span in classification.concept_spans] == [
        ("Python", 506, 512)
    ]
    assert all(
        span.text == source[span.start : span.end]
        for span in classification.concept_spans
    )
    report = validate_classification(source, classification)
    assert report.valid, report.errors


class _FixedOffsetTokenizer(_FakeTokenizer):
    """Tokenizer stub that reports caller-supplied character offsets."""

    def __init__(self, offsets: list[tuple[int, int]]) -> None:
        super().__init__()
        self._offsets = offsets

    def _tokenize(self, text: str) -> list[tuple[int, int]]:
        return list(self._offsets)


def test_adjacent_runs_merge_and_strip(tmp_path: Path) -> None:
    text = "Built Full Stack Web services"
    sentence = SentenceUnit(text=text, start=40, end=40 + len(text))
    source = "y" * sentence.start + text
    _write_metadata(tmp_path)
    model = TrainedObligationModel(
        tmp_path,
        _tokenizer_factory=lambda _directory: _FixedOffsetTokenizer(
            [(5, 10), (10, 16), (16, 20), (21, 29)]
        ),
        _encoder_factory=lambda _directory: _FakeEncoder(),
        _heads_factory=lambda _directory: _FakeClassifierHeads(
            span_token_labels=[0, 1, 2, 1, 0, 0]
        ),
    )

    (classification,) = model.classify([sentence])

    assert len(classification.concept_spans) == 1
    span = classification.concept_spans[0]
    assert span.text == "Full Stack Web"
    assert span.start == 46
    assert span.end == 60
    assert source[span.start : span.end] == span.text


def test_non_candidate_no_spans(tmp_path: Path) -> None:
    model, _tokenizer = _classifier(
        tmp_path,
        facing_probs=(0.97, 0.03),
        span_token_labels=[0, 1, 0, 1, 0, 0, 0],
    )
    sentence = SentenceUnit(text="Built Python and Docker services", start=0, end=32)

    (classification,) = model.classify([sentence])

    assert classification.candidate_facing is False
    assert classification.concept_spans == []
    assert classification.importance is RequirementImportance.UNKNOWN
    assert classification.family is RequirementFamily.OTHER
    assert classification.confidence == pytest.approx(0.97, abs=1e-4)
    assert classification.relation_hint is None


def test_classify_preserves_sentence_units(tmp_path: Path) -> None:
    model, _tokenizer = _classifier(tmp_path)
    sentence = SentenceUnit(
        text="Built Python services",
        start=42,
        end=63,
        section_heading="Experience",
        section_hint="candidate_qualifications",
    )

    (classification,) = model.classify([sentence])

    assert classification.sentence.text == sentence.text
    assert classification.sentence.start == sentence.start
    assert classification.sentence.end == sentence.end
    assert classification.sentence.section_heading == sentence.section_heading
    assert classification.sentence.section_hint == sentence.section_hint
    assert classification.sentence == sentence


def test_classifier_loader_closure(tmp_path: Path) -> None:
    _write_metadata(tmp_path)
    loader = classifier_model_loader(
        tmp_path,
        device="cpu",
        _tokenizer_factory=lambda _directory: _FakeTokenizer(),
        _encoder_factory=lambda _directory: _FakeEncoder(),
        _heads_factory=lambda _directory: _FakeClassifierHeads(
            facing_probs=(0.02, 0.98)
        ),
    )
    descriptor = ModelDescriptor(name="test/clf", revision="abcdef0", kind="classifier")

    model = loader(descriptor)

    assert isinstance(model, TrainedObligationModel)
    (classification,) = model.classify(
        [SentenceUnit(text="Python", start=0, end=6)]
    )
    assert classification.candidate_facing is True


def test_overlong_input_abstains(tmp_path: Path) -> None:
    judge, encoder = _judge(tmp_path, [0.97, 0.01, 0.01, 0.005, 0.005])
    premise = " ".join(["word"] * 300)

    result = judge.assess(premise, "The candidate has experience.")

    assert result == Judgment(EvidenceStatus.UNVERIFIABLE, None)
    assert encoder.calls == []
