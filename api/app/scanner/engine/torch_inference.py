"""Torch inference adapters for the trained scanner engine checkpoints. Loading is lazy and fails loudly when weights are missing."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.results import EvidenceStatus
from app.scanner.engine.judges import Judgment, ModelUnavailable
from app.scanner.engine.contracts import (
    ConceptSpan,
    ModelDescriptor,
    ObligationClassification,
    SentenceUnit,
)

CLASSIFIER_META = "metadata.json"
HEADS_FILE = "heads.pt"

_MAX_TOKENS = 256
_MAX_SPAN_LENGTH = 300
_MAX_SPANS = 4
_DEFAULT_SPAN_LABELS = ["O", "B", "I"]
_SPAN_TRIM_CHARS = frozenset(" \t\n\r\f\v.,;:!?·")

_JUDGE_STATUS = {
    "supported": EvidenceStatus.SUPPORTED,
    "partial": EvidenceStatus.PARTIAL,
    "conflicting": EvidenceStatus.CONFLICTING,
    "not_evidenced": EvidenceStatus.NOT_EVIDENCED,
    "unverifiable": EvidenceStatus.UNVERIFIABLE,
}

_QUOTED_STATUSES = frozenset(
    {EvidenceStatus.SUPPORTED, EvidenceStatus.PARTIAL, EvidenceStatus.CONFLICTING}
)

_Factory = Callable[[Path], Any]


def _as_path(model_dir: str | os.PathLike[str]) -> Path:
    return Path(model_dir)


def load_classifier_metadata(model_dir: str | os.PathLike[str]) -> dict:
    """Read ``metadata.json`` from a trained scanner2 model directory.

    A missing, unreadable, malformed, or non-object payload raises a
    ``RuntimeError`` naming the directory. Partial metadata is never returned.
    """

    directory = _as_path(model_dir)
    path = directory / CLASSIFIER_META
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(
            f"scanner2 model metadata missing: {path} (model dir: {directory})"
        ) from exc
    try:
        metadata = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"scanner2 model metadata is malformed: {path} (model dir: {directory})"
        ) from exc
    if not isinstance(metadata, dict):
        raise RuntimeError(
            f"scanner2 model metadata must be a JSON object: {path} (model dir: {directory})"
        )
    return metadata


def _label_strings(
    metadata: Mapping[str, object],
    key: str,
    model_dir: Path,
    *,
    default: Sequence[str] | None = None,
    aliases: Sequence[str] = (),
) -> list[str]:
    labels = metadata.get("labels")
    raw: object = None
    if isinstance(labels, Mapping):
        raw = labels.get(key)
        if raw is None:
            for alias in aliases:
                raw = labels.get(alias)
                if raw is not None:
                    break
    if raw is None:
        raw = metadata.get(key)
    if raw is None:
        for alias in aliases:
            raw = metadata.get(alias)
            if raw is not None:
                break
    if raw is None:
        raw = default
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(item, str) and item.strip() for item in raw)
    ):
        raise RuntimeError(
            f"scanner2 metadata field {key!r} is missing or malformed in {model_dir}"
        )
    return [str(item) for item in raw]


def _enum_labels(
    metadata: Mapping[str, object],
    key: str,
    enum_type: type[RequirementImportance] | type[RequirementFamily],
    model_dir: Path,
    *,
    aliases: Sequence[str] = (),
) -> list[RequirementImportance | RequirementFamily]:
    labels = _label_strings(metadata, key, model_dir, aliases=aliases)
    try:
        return [enum_type(label) for label in labels]
    except ValueError as exc:
        raise RuntimeError(
            f"scanner2 metadata field {key!r} has an unknown label in {model_dir}"
        ) from exc


def _judge_labels(metadata: Mapping[str, object], model_dir: Path) -> list[str]:
    raw = metadata.get("judge_labels", metadata.get("labels"))
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(item, str) and item.strip() for item in raw)
    ):
        raise RuntimeError(
            f"scanner2 judge labels are missing or malformed in {model_dir}"
        )
    labels = [item.strip().casefold() for item in raw]
    if len(labels) != len(_JUDGE_STATUS) or set(labels) != set(_JUDGE_STATUS):
        raise RuntimeError(
            f"scanner2 judge labels must contain exactly the five evidence statuses in {model_dir}"
        )
    return labels


def _default_tokenizer_factory(model_dir: Path) -> Any:
    from transformers import AutoTokenizer

    try:
        return AutoTokenizer.from_pretrained(
            str(model_dir), local_files_only=True, trust_remote_code=False
        )
    except Exception as exc:
        raise RuntimeError(
            f"scanner2 tokenizer missing or unreadable in {model_dir}: {exc}"
        ) from exc


def _default_encoder_factory(model_dir: Path) -> Any:
    from transformers import AutoModel

    try:
        encoder = AutoModel.from_pretrained(
            str(model_dir), local_files_only=True, trust_remote_code=False
        )
    except Exception as exc:
        raise RuntimeError(
            f"scanner2 encoder missing or unreadable in {model_dir}: {exc}"
        ) from exc
    encoder.eval()
    return encoder


def _load_heads_state(model_dir: Path) -> Mapping[str, Any]:
    import torch

    path = model_dir / HEADS_FILE
    if not path.is_file():
        raise RuntimeError(
            f"scanner2 heads file missing: {path} (model dir: {model_dir})"
        )
    try:
        state = torch.load(path, map_location="cpu", weights_only=True)
    except Exception as exc:
        raise RuntimeError(
            f"scanner2 heads file unreadable: {path} (model dir: {model_dir})"
        ) from exc
    if not isinstance(state, Mapping):
        raise RuntimeError(
            f"scanner2 heads file must contain state dictionaries: {path} (model dir: {model_dir})"
        )
    return state


def _linear_from_state(state: Any, model_dir: Path, key: str) -> Any:
    import torch.nn as nn

    if not isinstance(state, Mapping) or "weight" not in state:
        raise RuntimeError(
            f"scanner2 heads file is missing {key!r} weights in {model_dir}"
        )
    weight = state["weight"]
    try:
        out_features, in_features = int(weight.shape[0]), int(weight.shape[1])
    except (AttributeError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError(
            f"scanner2 heads file has malformed {key!r} weights in {model_dir}"
        ) from exc
    module = nn.Linear(in_features, out_features)
    module.load_state_dict(state)
    return module


class _LinearHeads:
    """Plain container for the reconstructed linear heads."""

    def __init__(self, modules: Mapping[str, Any], model_dir: Path) -> None:
        self._modules = dict(modules)
        self._model_dir = model_dir

    def to(self, device: str) -> _LinearHeads:
        for module in self._modules.values():
            module.to(device)
        return self

    def eval(self) -> _LinearHeads:
        for module in self._modules.values():
            module.eval()
        return self


class _ClassifierHeads(_LinearHeads):
    def head_weight_dtype(self, name: str) -> Any:
        """Return a named head's weight dtype.

        The encoder checkpoint can be half precision while ``heads.pt`` is
        float32, so callers must align tensors with the target head first.
        """

        return self._modules[name].weight.dtype

    def __call__(
        self,
        hidden: Any,
        *,
        attention_mask: Any = None,
        pooled: Any = None,
    ) -> dict[str, Any]:
        if pooled is None:
            pooled = _mean_pool(hidden, attention_mask)
        return {
            "facing": self._modules["facing"](pooled),
            "importance": self._modules["importance"](pooled),
            "family": self._modules["family"](pooled),
            "span": self._modules["span"](hidden),
        }


class _JudgeHeads(_LinearHeads):
    def __call__(
        self,
        hidden: Any,
        *,
        attention_mask: Any = None,
        pooled: Any = None,
    ) -> dict[str, Any]:
        if pooled is None:
            pooled = _mean_pool(hidden, attention_mask)
        return {"logits": self._modules["classifier"](pooled)}


def _default_heads_factory(model_dir: Path) -> Any:
    """Reconstruct the four training heads from ``heads.pt`` state dicts."""

    state = _load_heads_state(model_dir)
    modules = {
        key: _linear_from_state(state.get(key), model_dir, key)
        for key in ("facing", "importance", "family", "span")
    }
    return _ClassifierHeads(modules, model_dir)


def _default_judge_heads_factory(model_dir: Path) -> Any:
    """Reconstruct the five-way judge head from ``heads.pt`` state dicts."""

    state = _load_heads_state(model_dir)
    modules = {
        "classifier": _linear_from_state(state.get("classifier"), model_dir, "classifier")
    }
    return _JudgeHeads(modules, model_dir)


def _invoke_factory(factory: _Factory, model_dir: Path) -> Any:
    """Call an injectable loader hook, tolerating zero-argument test stubs."""

    try:
        return factory(model_dir)
    except TypeError:
        return factory()


def _prepare_module(module: Any, device: str) -> Any:
    if hasattr(module, "to"):
        module = module.to(device)
    if hasattr(module, "eval"):
        module.eval()
    return module


def _prepare_inputs(encoded: Mapping[str, Any], device: str) -> dict[str, Any]:
    prepared: dict[str, Any] = {}
    for key, value in encoded.items():
        if key in {"offset_mapping", "offset_mappings"}:
            continue
        if hasattr(value, "to"):
            value = value.to(device)
        prepared[key] = value
    return prepared


def _offsets_from(encoded: Mapping[str, Any], model_dir: Path) -> list[tuple[int, int]]:
    offsets = encoded.get("offset_mapping")
    if offsets is None:
        offsets = encoded.get("offset_mappings")
    if offsets is None:
        raise RuntimeError(
            f"scanner2 tokenizer did not return offset mappings in {model_dir}"
        )
    if hasattr(offsets, "tolist"):
        offsets = offsets.tolist()
    # Unwrap a single-example batch such as [[(start, end), ...]] or a
    # tensor-shaped [[[start, end], ...]].
    if (
        isinstance(offsets, (list, tuple))
        and len(offsets) == 1
        and isinstance(offsets[0], (list, tuple))
        and offsets[0]
        and isinstance(offsets[0][0], (list, tuple))
    ):
        offsets = offsets[0]
    result: list[tuple[int, int]] = []
    for item in offsets:
        start, end = item
        result.append((int(start), int(end)))
    return result


def _to_tensor(value: Any) -> Any:
    import torch

    if isinstance(value, torch.Tensor):
        return value.detach().to(dtype=torch.float32, device="cpu")
    return torch.as_tensor(value, dtype=torch.float32)


def _flat_logits(value: Any) -> Any:
    tensor = _to_tensor(value).reshape(-1)
    if tensor.numel() == 0:
        raise RuntimeError("scanner2 head returned empty logits")
    return tensor


def _span_logits(value: Any) -> Any:
    tensor = _to_tensor(value)
    while tensor.dim() > 2 and tensor.shape[0] == 1:
        tensor = tensor[0]
    if tensor.dim() == 1:
        tensor = tensor.unsqueeze(0)
    if tensor.dim() != 2:
        raise RuntimeError("scanner2 span head must return a token-by-label matrix")
    return tensor


def _head_value(result: Any, names: Sequence[str]) -> Any:
    if isinstance(result, Mapping):
        for name in names:
            if name in result:
                return result[name]
        return None
    if isinstance(result, (tuple, list)):
        return None
    for name in names:
        if hasattr(result, name):
            return getattr(result, name)
    return None


def _call_heads(heads: Any, hidden: Any, attention_mask: Any, pooled: Any) -> Any:
    if not callable(heads):
        return heads
    try:
        return heads(hidden, attention_mask=attention_mask, pooled=pooled)
    except TypeError:
        return heads(pooled)


def _hidden_state(output: Any) -> Any:
    if hasattr(output, "last_hidden_state"):
        return output.last_hidden_state
    if isinstance(output, Mapping) and "last_hidden_state" in output:
        return output["last_hidden_state"]
    if hasattr(output, "shape"):
        return output
    raise RuntimeError("scanner2 encoder did not return hidden states")


def _mean_pool(hidden: Any, attention_mask: Any) -> Any:
    import torch

    hidden = torch.as_tensor(hidden)
    if hidden.dim() == 2:
        hidden = hidden.unsqueeze(0)
    mask = torch.as_tensor(attention_mask)
    if mask.dim() == 1:
        mask = mask.unsqueeze(0)
    weights = mask.to(dtype=hidden.dtype).unsqueeze(-1)
    totals = (hidden * weights).sum(dim=1)
    counts = weights.sum(dim=1).clamp(min=1.0)
    return totals / counts


def _classifier_head_parts(result: Any) -> tuple[Any, Any, Any, Any]:
    if isinstance(result, (tuple, list)) and len(result) >= 4:
        return result[0], result[1], result[2], result[3]
    facing = _head_value(result, ("facing", "facing_logits"))
    importance = _head_value(result, ("importance", "importance_logits"))
    family = _head_value(result, ("family", "family_logits"))
    span = _head_value(result, ("span", "span_logits", "spans"))
    if facing is None or importance is None or family is None or span is None:
        raise RuntimeError("scanner2 classifier heads did not return all four logits")
    return facing, importance, family, span


def _judge_head_logits(result: Any) -> Any:
    if hasattr(result, "logits"):
        result = result.logits
    elif isinstance(result, Mapping):
        for key in ("logits", "judge", "status", "nli"):
            if key in result:
                result = result[key]
                break
    return _flat_logits(result)


def _span_label_indices(labels: Sequence[str]) -> tuple[int | None, int | None]:
    begin: int | None = None
    inside: int | None = None
    for index, label in enumerate(labels):
        normalized = label.strip().casefold()
        if normalized.startswith("b") and begin is None:
            begin = index
        elif normalized.startswith("i") and inside is None:
            inside = index
    return begin, inside


def _binary_label_indices(labels: Sequence[str], model_dir: Path) -> tuple[int, int]:
    normalized = [label.strip().casefold() for label in labels]
    true_index = normalized.index("true") if "true" in normalized else 1
    false_index = normalized.index("false") if "false" in normalized else 0
    if true_index == false_index or max(true_index, false_index) >= len(normalized):
        raise RuntimeError(
            f"scanner2 metadata field 'facing' must define false and true in {model_dir}"
        )
    return true_index, false_index


class TrainedObligationModel:
    """Multi-head obligation classifier backed by local torch weights."""

    def __init__(
        self,
        model_dir: str | os.PathLike[str],
        *,
        device: str = "cpu",
        face_threshold: float = 0.5,
        _encoder_factory: _Factory | None = None,
        _tokenizer_factory: _Factory | None = None,
        _heads_factory: _Factory | None = None,
    ) -> None:
        if not 0.0 <= face_threshold <= 1.0:
            raise ValueError("face_threshold must be between 0 and 1")
        self._model_dir = _as_path(model_dir)
        self._device = device
        self._face_threshold = face_threshold
        self._encoder_factory = _encoder_factory or _default_encoder_factory
        self._tokenizer_factory = _tokenizer_factory or _default_tokenizer_factory
        self._heads_factory = _heads_factory or _default_heads_factory

        self._loaded = False
        self._tokenizer: Any = None
        self._encoder: Any = None
        self._heads: Any = None
        self._importance_labels: list[RequirementImportance] = []
        self._family_labels: list[RequirementFamily] = []
        self._span_labels: list[str] = []
        self._span_begin: int | None = None
        self._span_inside: int | None = None
        self._facing_true = 1
        self._facing_false = 0

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        metadata = load_classifier_metadata(self._model_dir)
        importance_labels = _enum_labels(
            metadata,
            "importance",
            RequirementImportance,
            self._model_dir,
            aliases=("importance_labels",),
        )
        family_labels = _enum_labels(
            metadata,
            "family",
            RequirementFamily,
            self._model_dir,
            aliases=("family_labels",),
        )
        span_labels = _label_strings(
            metadata,
            "span",
            self._model_dir,
            default=_DEFAULT_SPAN_LABELS,
            aliases=("span_labels",),
        )
        facing_labels = _label_strings(
            metadata,
            "facing",
            self._model_dir,
            default=["false", "true"],
            aliases=("facing_labels",),
        )
        try:
            tokenizer = _invoke_factory(self._tokenizer_factory, self._model_dir)
            encoder = _invoke_factory(self._encoder_factory, self._model_dir)
            heads = _invoke_factory(self._heads_factory, self._model_dir)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(
                f"failed to load scanner2 classifier from {self._model_dir}"
            ) from exc
        self._tokenizer = tokenizer
        self._encoder = _prepare_module(encoder, self._device)
        self._heads = _prepare_module(heads, self._device)
        self._importance_labels = [
            label for label in importance_labels if isinstance(label, RequirementImportance)
        ]
        self._family_labels = [
            label for label in family_labels if isinstance(label, RequirementFamily)
        ]
        self._span_labels = span_labels
        self._span_begin, self._span_inside = _span_label_indices(span_labels)
        self._facing_true, self._facing_false = _binary_label_indices(
            facing_labels, self._model_dir
        )
        self._loaded = True

    def classify(self, sentences: Sequence[SentenceUnit]) -> list[ObligationClassification]:
        if not sentences:
            return []
        self._ensure_loaded()
        return [self._classify_sentence(sentence) for sentence in sentences]

    def _classify_sentence(self, sentence: SentenceUnit) -> ObligationClassification:
        import torch

        encoded = self._tokenizer(
            sentence.text,
            max_length=_MAX_TOKENS,
            truncation=True,
            return_offsets_mapping=True,
            return_tensors="pt",
        )
        offsets = _offsets_from(encoded, self._model_dir)
        inputs = _prepare_inputs(encoded, self._device)

        with torch.inference_mode():
            output = self._encoder(**inputs)
            hidden = _hidden_state(output)
            attention_mask = inputs.get("attention_mask")
            if attention_mask is None:
                attention_mask = torch.ones(
                    hidden.shape[:-1], dtype=torch.float32, device=hidden.device
                )
            pooled = _mean_pool(hidden, attention_mask)
            if isinstance(self._heads, _ClassifierHeads):
                # Mirror the trainer: the encoder may be half precision while
                # heads.pt is float32, so align each tensor with its head first.
                pooled = pooled.to(dtype=self._heads.head_weight_dtype("facing"))
                hidden = hidden.to(dtype=self._heads.head_weight_dtype("span"))
            head_output = _call_heads(self._heads, hidden, attention_mask, pooled)

        facing_logits, importance_logits, family_logits, span_logits = (
            _classifier_head_parts(head_output)
        )
        facing = _flat_logits(facing_logits)
        if facing.numel() <= max(self._facing_true, self._facing_false):
            raise RuntimeError("scanner2 facing head must return two logits")
        facing_probs = torch.softmax(facing, dim=0)
        true_probability = float(facing_probs[self._facing_true].item())
        false_probability = float(facing_probs[self._facing_false].item())
        candidate = true_probability >= self._face_threshold

        if not candidate:
            return ObligationClassification(
                sentence=sentence,
                candidate_facing=False,
                confidence=round(false_probability, 4),
                importance=RequirementImportance.UNKNOWN,
                family=RequirementFamily.OTHER,
                concept_spans=[],
                constraint_spans=[],
                relation_hint=None,
            )

        importance_head = _flat_logits(importance_logits)
        family_head = _flat_logits(family_logits)
        if importance_head.numel() != len(self._importance_labels):
            raise RuntimeError(
                f"scanner2 importance head/logits mismatch in {self._model_dir}"
            )
        if family_head.numel() != len(self._family_labels):
            raise RuntimeError(
                f"scanner2 family head/logits mismatch in {self._model_dir}"
            )
        importance = self._importance_labels[int(importance_head.argmax().item())]
        family = self._family_labels[int(family_head.argmax().item())]
        spans = self._decode_spans(sentence, offsets, span_logits)

        return ObligationClassification(
            sentence=sentence,
            candidate_facing=True,
            confidence=round(true_probability, 4),
            importance=importance,
            family=family,
            concept_spans=spans,
            constraint_spans=[],
            relation_hint=None,
        )

    def _decode_spans(
        self,
        sentence: SentenceUnit,
        offsets: Sequence[tuple[int, int]],
        span_logits: Any,
    ) -> list[ConceptSpan]:
        import torch

        text = sentence.text
        matrix = _span_logits(span_logits)
        if matrix.shape[-1] != len(self._span_labels):
            raise RuntimeError(
                f"scanner2 span head/label mismatch in {self._model_dir}"
            )
        if self._span_begin is None:
            return []
        probabilities = torch.softmax(matrix, dim=-1)
        limit = min(matrix.shape[0], len(offsets))

        runs: list[tuple[int, int, list[float]]] = []
        run_start: int | None = None
        run_end: int | None = None
        run_probabilities: list[float] = []

        def flush() -> None:
            nonlocal run_start, run_end, run_probabilities
            if run_start is not None and run_end is not None and run_end > run_start:
                runs.append((run_start, run_end, list(run_probabilities)))
            run_start = None
            run_end = None
            run_probabilities = []

        for index in range(limit):
            label_index = int(matrix[index].argmax().item())
            start, end = offsets[index]
            if end <= start:
                flush()
                continue
            token_probability = float(probabilities[index, label_index].item())
            if label_index == self._span_begin:
                flush()
                run_start = start
                run_end = end
                run_probabilities = [token_probability]
            elif label_index == self._span_inside and run_start is not None:
                run_end = end
                run_probabilities.append(token_probability)
            else:
                flush()
        flush()

        # Merge runs separated by at most a single character (typically one
        # space) so a phrase fragmented across adjacent BIO runs stays whole.
        merged: list[tuple[int, int, list[float]]] = []
        for start, end, run_probabilities in runs:
            if merged and start <= merged[-1][1] + 1:
                previous_start, previous_end, previous_probabilities = merged[-1]
                merged[-1] = (
                    previous_start,
                    max(previous_end, end),
                    previous_probabilities + run_probabilities,
                )
            else:
                merged.append((start, end, run_probabilities))

        spans: list[ConceptSpan] = []
        for start, end, run_probabilities in merged:
            start = max(0, min(start, len(text)))
            end = max(0, min(end, len(text)))
            while start < end and text[start] in _SPAN_TRIM_CHARS:
                start += 1
            while end > start and text[end - 1] in _SPAN_TRIM_CHARS:
                end -= 1
            if end <= start:
                continue
            # Derive the text from the source slice before shifting the offsets
            # into the absolute coordinates of the containing document.
            span_text = text[start:end]
            if len(span_text) > _MAX_SPAN_LENGTH:
                continue
            confidence = sum(run_probabilities) / len(run_probabilities)
            spans.append(
                ConceptSpan(
                    text=span_text,
                    start=start + sentence.start,
                    end=end + sentence.start,
                    confidence=confidence,
                )
            )

        spans.sort(key=lambda span: (-span.confidence, span.start))
        return spans[:_MAX_SPANS]


class CrossEncoderJudge:
    """Five-way cross-encoder evidence judge backed by local torch weights."""

    def __init__(
        self,
        model_dir: str | os.PathLike[str],
        *,
        device: str = "cpu",
        confidence_floor: float = 0.9,
        _encoder_factory: _Factory | None = None,
        _tokenizer_factory: _Factory | None = None,
        _heads_factory: _Factory | None = None,
    ) -> None:
        if not 0.0 <= confidence_floor <= 1.0:
            raise ValueError("confidence_floor must be between 0 and 1")
        self._model_dir = _as_path(model_dir)
        self._device = device
        self._confidence_floor = confidence_floor
        self._encoder_factory = _encoder_factory or _default_encoder_factory
        self._tokenizer_factory = _tokenizer_factory or _default_tokenizer_factory
        self._heads_factory = _heads_factory or _default_judge_heads_factory

        self._loaded = False
        self._tokenizer: Any = None
        self._encoder: Any = None
        self._heads: Any = None
        self._labels: list[str] = []

    @property
    def identity(self) -> str:
        return f"crossencoder:{os.path.basename(os.path.normpath(os.fspath(self._model_dir)))}"

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        try:
            metadata = load_classifier_metadata(self._model_dir)
            labels = _judge_labels(metadata, self._model_dir)
            tokenizer = _invoke_factory(self._tokenizer_factory, self._model_dir)
            encoder = _invoke_factory(self._encoder_factory, self._model_dir)
            heads = _invoke_factory(self._heads_factory, self._model_dir)
        except ModelUnavailable:
            raise
        except Exception as exc:
            raise ModelUnavailable(
                f"scanner2 cross-encoder unavailable in {self._model_dir}"
            ) from exc
        self._tokenizer = tokenizer
        self._encoder = _prepare_module(encoder, self._device)
        self._heads = _prepare_module(heads, self._device)
        self._labels = labels
        self._loaded = True

    def assess(self, premise: str, hypothesis: str) -> Judgment:
        import torch

        try:
            self._ensure_loaded()
            encoded = self._tokenizer(
                premise,
                hypothesis,
                truncation=False,
                return_tensors="pt",
            )
            input_ids = encoded.get("input_ids")
            if input_ids is None:
                raise RuntimeError(
                    f"scanner2 cross-encoder tokenizer returned no input ids in {self._model_dir}"
                )
            if int(input_ids.shape[-1]) > _MAX_TOKENS:
                return Judgment(EvidenceStatus.UNVERIFIABLE, None)
            inputs = _prepare_inputs(encoded, self._device)
            with torch.inference_mode():
                output = self._encoder(**inputs)
                hidden = _hidden_state(output)
                attention_mask = inputs.get("attention_mask")
                if attention_mask is None:
                    attention_mask = torch.ones(
                        hidden.shape[:-1], dtype=torch.float32, device=hidden.device
                    )
                pooled = _mean_pool(hidden, attention_mask)
                head_output = _call_heads(self._heads, hidden, attention_mask, pooled)
            logits = _judge_head_logits(head_output)
            if logits.numel() != len(self._labels):
                raise RuntimeError(
                    f"scanner2 judge head/label mismatch in {self._model_dir}"
                )
            probabilities = torch.softmax(logits, dim=0)
            index = int(probabilities.argmax().item())
            confidence = float(probabilities[index].item())
            if confidence < self._confidence_floor:
                return Judgment(EvidenceStatus.UNVERIFIABLE, None)
            status = _JUDGE_STATUS[self._labels[index]]
            quote = premise if status in _QUOTED_STATUSES else None
            return Judgment(status, quote)
        except ModelUnavailable:
            raise
        except Exception as exc:
            raise ModelUnavailable(
                f"scanner2 cross-encoder inference failed in {self._model_dir}"
            ) from exc


def classifier_model_loader(
    model_dir: str | os.PathLike[str],
    *,
    device: str = "cpu",
    **factory_kwargs: Any,
) -> Callable[[ModelDescriptor], TrainedObligationModel]:
    """Return a ``TrainedObligationClassifier`` model-loader closure."""

    def load(_descriptor: ModelDescriptor) -> TrainedObligationModel:
        return TrainedObligationModel(model_dir, device=device, **factory_kwargs)

    return load


__all__ = [
    "CLASSIFIER_META",
    "CrossEncoderJudge",
    "TrainedObligationModel",
    "classifier_model_loader",
    "load_classifier_metadata",
]
