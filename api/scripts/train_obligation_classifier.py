"""Train the scanner2 sentence-obligation classifier.

DeBERTa-v3-small + mean pool + facing/importance/family/span heads.  Corpus
labels supervise every head; ESCO skill sentences supervise only spans.
``--dry-run`` never downloads a model or tokenizer.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import random
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import torch
import torch.nn as nn
import torch.nn.functional as F

BASE_MODEL = "microsoft/deberta-v3-small"
BASE_REVISION = "a36c739020e01763fe789b4b85e2df55d6180012"

FACING_LABELS = ["false", "true"]
IMPORTANCE_LABELS = ["required", "preferred", "unknown"]
FAMILY_LABELS = [
    "technical_skill", "experience", "education", "certification",
    "responsibility", "behavioral", "language", "eligibility", "other",
    "benefit", "company_info", "process",
]
SPAN_LABELS = ["O", "B", "I"]

DEFAULT_CORPUS = "data/scanner2_corpus/corpus_sentence_labels.json"
DEFAULT_ESCO = "data/scanner2_corpus/esco_skill_sentences.json"
DEFAULT_EVAL_A = "data/scanner2_corpus/accepted_labels_eval_a.json"
DEFAULT_EVAL_B = "data/scanner2_corpus/accepted_labels_eval_b.json"
DEFAULT_SENTENCES_TRAIN = "data/scanner2_corpus/jd_sentences_train.json"
DEFAULT_TEXTS_TRAIN = "data/scanner2_corpus/jd_texts_train.json"
DEFAULT_SENTENCES_EVAL = "data/scanner2_corpus/jd_sentences_eval.json"
DEFAULT_TEXTS_EVAL = "data/scanner2_corpus/jd_texts_eval.json"
DEFAULT_OUT = "models/scanner2/classifier"
MAX_LENGTH = 256
CLASSIFICATION_LOSS_WEIGHT = 2.0


def load_items(path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError(f"{path}: expected an object with an items list")
    return payload["items"]


def load_sentence_texts(sentences_path: str | Path, texts_path: str | Path | None = None) -> dict[str, str]:
    """Map sentence ids to text, using jd_texts to verify stored offsets."""

    texts: dict[int, str] = {}
    if texts_path is not None:
        for item in load_items(texts_path):
            if isinstance(item.get("jd_index"), int) and isinstance(item.get("text"), str):
                texts[item["jd_index"]] = item["text"]
    result: dict[str, str] = {}
    for item in load_items(sentences_path):
        item_id, sentence = item.get("id"), item.get("sentence")
        if not isinstance(item_id, str) or not isinstance(sentence, str):
            continue
        jd_text, start, end = texts.get(item.get("jd_index")), item.get("start"), item.get("end")
        verified = (isinstance(jd_text, str) and isinstance(start, int) and isinstance(end, int)
                    and jd_text[start:end] == sentence)
        result[item_id] = jd_text[start:end] if verified else sentence
    return result


def locate_skill_span(sentence: str, skill: str) -> tuple[int, int] | None:
    index = sentence.lower().find(skill.lower()) if skill else -1
    return None if index < 0 else (index, index + len(skill))


def bio_tags_from_spans(token_offsets: Sequence[Sequence[int]], spans: Sequence[Sequence[int]]) -> list[int]:
    """BIO ids for token offsets: 0=O, 1=B, 2=I."""

    tags = [0] * len(token_offsets)
    for start, end in spans:
        first = True
        for index, (token_start, token_end) in enumerate(token_offsets):
            if token_end <= token_start or token_end <= start or token_start >= end:
                continue
            tags[index], first = (1 if first else 2), False
    return tags


def _index_of(labels: Sequence[str], value: Any, item_id: str) -> int:
    try:
        return list(labels).index(str(value))
    except ValueError as error:
        raise ValueError(f"{item_id}: unknown label {value!r}") from error


def build_corpus_examples(
    labels: str | Sequence[str], sentences: str | Path, texts: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Resolve sentence text and local span offsets for corpus label items."""

    paths = [labels] if isinstance(labels, (str, Path)) else list(labels)
    texts_by_id = load_sentence_texts(sentences, texts)
    examples: list[dict[str, Any]] = []
    for path in paths:
        for item in load_items(path):
            item_id = item.get("id")
            sentence = texts_by_id.get(item_id) if isinstance(item_id, str) else None
            if not isinstance(item_id, str) or sentence is None:
                continue
            spans = []
            for span in item.get("concept_spans") or []:
                text = span.get("text") if isinstance(span, Mapping) else None
                index = sentence.find(text) if isinstance(text, str) and text else -1
                if index >= 0:
                    spans.append([index, index + len(text)])
            examples.append({
                "id": item_id, "text": sentence,
                "facing": _index_of(FACING_LABELS, str(bool(item.get("candidate_facing"))).lower(), item_id),
                "importance": _index_of(IMPORTANCE_LABELS, item.get("importance"), item_id),
                "family": _index_of(FAMILY_LABELS, item.get("family"), item_id), "spans": spans,
            })
    return examples


def build_esco_examples(esco_path: str | Path, max_items: int = 20000) -> list[dict[str, Any]]:
    """Span-only examples; sentences without the skill are skipped."""

    examples: list[dict[str, Any]] = []
    for item in load_items(esco_path):
        if len(examples) >= max_items:
            break
        item_id, sentence, skill = item.get("id"), item.get("sentence"), item.get("skill")
        if not all(isinstance(value, str) for value in (item_id, sentence, skill)):
            continue
        span = locate_skill_span(sentence, skill)
        if span is not None:
            examples.append({"id": item_id, "text": sentence, "facing": None, "importance": None,
                             "family": None, "spans": [[span[0], span[1]]]})
    return examples


def stable_hash(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest(), 16)


def split_examples(examples: Sequence[dict[str, Any]], val_mod: int = 10) -> tuple[list, list]:
    train, val = [], []
    for example in examples:
        (val if stable_hash(example["id"]) % val_mod == 0 else train).append(example)
    return train, val


def class_weights(labels: Sequence[int], num_classes: int) -> list[float]:
    """Inverse-sqrt-frequency weights normalized to mean 1."""

    counts = Counter(int(label) for label in labels)
    raw = [1.0 / math.sqrt(counts[i]) if counts.get(i, 0) > 0 else 1.0 for i in range(num_classes)]
    return [value / (sum(raw) / num_classes) for value in raw]


def seed_everything(seed: int) -> None:
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except Exception:  # numpy is optional for the dry run
        pass
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    try:
        torch.use_deterministic_algorithms(True)
    except RuntimeError:
        torch.use_deterministic_algorithms(False)


def resolve_device(device: str) -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else torch.device(device)


class WhitespaceTokenizer:
    """Trivial tokenizer used by ``--dry-run``; no downloads."""

    def __init__(self, vocab_size: int = 128) -> None:
        self.vocab_size = vocab_size

    def __call__(self, text: str, text_pair: str | None = None, truncation: bool = True,
                 max_length: int = MAX_LENGTH, return_offsets_mapping: bool = True, **_: Any) -> dict:
        del text_pair  # the classifier is single-segment
        ids, offsets, cursor = [101], [(0, 0)], 0
        for word in text.split():
            start = text.find(word, cursor)
            cursor = start + len(word)
            digest = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
            ids.append(3 + digest % (self.vocab_size - 4))
            offsets.append((start, cursor))
        ids.append(102)
        offsets.append((0, 0))
        if truncation and len(ids) > max_length:
            ids, offsets = ids[:max_length], offsets[:max_length]
        result = {"input_ids": ids, "attention_mask": [1] * len(ids)}
        if return_offsets_mapping:
            result["offset_mapping"] = offsets
        return result


def tokenize_example(tokenizer: Any, example: Mapping[str, Any]) -> dict[str, Any]:
    encoded = tokenizer(example["text"], truncation=True, max_length=MAX_LENGTH, return_offsets_mapping=True)
    offsets = [tuple(map(int, pair)) for pair in encoded["offset_mapping"]]
    span_mask = [1 if end > start else 0 for start, end in offsets]
    tags = [tag if mask else 0 for tag, mask in zip(bio_tags_from_spans(offsets, example["spans"]), span_mask)]
    has_heads = example["facing"] is not None
    return {
        "id": example["id"], "input_ids": list(encoded["input_ids"]), "span_mask": span_mask, "tags": tags,
        "attention_mask": list(encoded["attention_mask"]),
        "facing": example["facing"] if has_heads else 0, "importance": example["importance"] if has_heads else 0,
        "family": example["family"] if has_heads else 0, "head_mask": 1 if has_heads else 0,
    }


def collate_features(features: Sequence[Mapping[str, Any]]) -> dict[str, torch.Tensor]:
    width = max(len(feature["input_ids"]) for feature in features)

    def padded(key: str) -> torch.Tensor:
        return torch.tensor([list(f[key]) + [0] * (width - len(f[key])) for f in features], dtype=torch.long)

    return {
        "input_ids": padded("input_ids"), "attention_mask": padded("attention_mask"),
        "span_mask": padded("span_mask"), "tags": padded("tags"),
        "facing": torch.tensor([f["facing"] for f in features], dtype=torch.long),
        "importance": torch.tensor([f["importance"] for f in features], dtype=torch.long),
        "family": torch.tensor([f["family"] for f in features], dtype=torch.long),
        "head_mask": torch.tensor([f["head_mask"] for f in features], dtype=torch.long),
    }


class StubEncoder(nn.Module):
    def __init__(self, vocab_size: int = 128, hidden_size: int = 8) -> None:
        super().__init__()
        self.embed, self.config = nn.Embedding(vocab_size, hidden_size), SimpleNamespace(hidden_size=hidden_size)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor | None = None):
        del attention_mask
        return SimpleNamespace(last_hidden_state=self.embed(input_ids))


class ObligationClassifier(nn.Module):
    def __init__(self, encoder: nn.Module, hidden_size: int) -> None:
        super().__init__()
        self.encoder = encoder
        self.facing = nn.Linear(hidden_size, len(FACING_LABELS))
        self.importance = nn.Linear(hidden_size, len(IMPORTANCE_LABELS))
        self.family = nn.Linear(hidden_size, len(FAMILY_LABELS))
        self.span = nn.Linear(hidden_size, len(SPAN_LABELS))

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> dict[str, torch.Tensor]:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1.0)
        pooled = pooled.to(self.facing.weight.dtype)
        span_input = hidden.to(self.span.weight.dtype)
        return {"facing": self.facing(pooled), "importance": self.importance(pooled),
                "family": self.family(pooled), "span": self.span(span_input)}


def masked_cross_entropy(logits: torch.Tensor, targets: torch.Tensor, mask: torch.Tensor,
                         weight: torch.Tensor | None = None) -> torch.Tensor:
    if mask.sum() == 0:
        return logits.sum() * 0.0
    return (F.cross_entropy(logits, targets, weight=weight, reduction="none") * mask).sum() / mask.sum().clamp(min=1)


def compute_loss(outputs: Mapping[str, torch.Tensor], batch: Mapping[str, torch.Tensor],
                 head_weights: Mapping[str, torch.Tensor]) -> torch.Tensor:
    mask = batch["head_mask"].to(outputs["facing"].dtype)
    loss = masked_cross_entropy(outputs["facing"], batch["facing"], mask, head_weights["facing"])
    loss += masked_cross_entropy(outputs["importance"], batch["importance"], mask, head_weights["importance"])
    loss += masked_cross_entropy(outputs["family"], batch["family"], mask, head_weights["family"])
    span_mask = batch["span_mask"].to(outputs["span"].dtype)
    per_token = F.cross_entropy(
        outputs["span"].reshape(-1, len(SPAN_LABELS)),
        batch["tags"].reshape(-1),
        weight=head_weights["span"],
        reduction="none",
    )
    span_loss = (per_token * span_mask.reshape(-1)).sum() / span_mask.sum().clamp(min=1)
    return CLASSIFICATION_LOSS_WEIGHT * loss + span_loss


def predict_features(model: nn.Module, features: Sequence[Mapping[str, Any]], device: torch.device,
                     batch_size: int = 32) -> list[dict[str, Any]]:
    model.eval()
    predictions: list[dict[str, Any]] = []
    with torch.no_grad():
        for start in range(0, len(features), batch_size):
            chunk = features[start : start + batch_size]
            batch = collate_features(chunk)
            outputs = model(input_ids=batch["input_ids"].to(device), attention_mask=batch["attention_mask"].to(device))
            heads = {name: outputs[name].argmax(-1).cpu().tolist() for name in ("facing", "importance", "family", "span")}
            for row, feature in enumerate(chunk):
                predictions.append({
                    "facing": heads["facing"][row], "importance": heads["importance"][row],
                    "family": heads["family"][row], "tags": heads["span"][row][: len(feature["tags"])],
                })
    return predictions


def span_token_f1(features: Sequence[Mapping[str, Any]], predictions: Sequence[Mapping[str, Any]]) -> float:
    tp = fp = fn = 0
    for feature, prediction in zip(features, predictions):
        for gold, predicted, mask in zip(feature["tags"], prediction["tags"], feature["span_mask"]):
            if not mask:
                continue
            if gold == predicted:
                if gold != 0:
                    tp += 1
                continue
            if predicted != 0:
                fp += 1
            if gold != 0:
                fn += 1
    denominator = 2 * tp + fp + fn
    return 0.0 if denominator == 0 else (2 * tp) / denominator


def metrics_from_predictions(features: Sequence[Mapping[str, Any]],
                             predictions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    pairs = [(f, p) for f, p in zip(features, predictions) if f["head_mask"]]
    facing = [(f["facing"], p["facing"]) for f, p in pairs]

    def acc(key: str) -> float:
        values = [(f[key], p[key]) for f, p in pairs]
        return 0.0 if not values else sum(g == q for g, q in values) / len(values)

    tp = sum(g == 1 and p == 1 for g, p in facing)
    predicted_true, gold_true = sum(p == 1 for _, p in facing), sum(g == 1 for g, _ in facing)
    return {
        "facing_acc": acc("facing"),
        "facing_precision_true": tp / predicted_true if predicted_true else 0.0,
        "facing_recall_true": tp / gold_true if gold_true else 0.0,
        "importance_acc": acc("importance"), "family_acc": acc("family"),
        "span_token_f1": span_token_f1(features, predictions),
    }


def facing_confusion(features: Sequence[Mapping[str, Any]],
                     predictions: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    confusion = {label: {other: 0 for other in FACING_LABELS} for label in FACING_LABELS}
    for feature, prediction in zip(features, predictions):
        if feature["head_mask"]:
            confusion[FACING_LABELS[feature["facing"]]][FACING_LABELS[prediction["facing"]]] += 1
    return confusion


def save_checkpoint(model: ObligationClassifier, out: str | Path, metadata: dict[str, Any]) -> None:
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    torch.save({name: getattr(model, name).state_dict() for name in ("facing", "importance", "family", "span")},
               target / "heads.pt")
    (target / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sanitize_tokenizer_config(out_dir: str | Path) -> None:
    """Drop ``extra_special_tokens`` from a saved tokenizer config.

    Recent transformers writes ``extra_special_tokens`` as a list of token
    strings during ``save_pretrained``, but installed loaders expect a mapping
    and fail with ``'list' object has no attribute 'keys'``. The standard
    ``pad_token``/``cls_token``/``sep_token`` fields already cover those
    tokens, so the redundant key is removed before the model ships.
    """

    path = Path(out_dir) / "tokenizer_config.json"
    if not path.is_file():
        return
    config = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(config, dict) and "extra_special_tokens" in config:
        del config["extra_special_tokens"]
        path.write_text(json.dumps(config, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def build_real_model(device: torch.device) -> tuple[Any, ObligationClassifier]:
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    encoder = AutoModel.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    return tokenizer, ObligationClassifier(encoder, int(encoder.config.hidden_size)).to(device)


def load_saved_model(out: str | Path, device: torch.device) -> tuple[Any, ObligationClassifier]:
    from transformers import AutoModel, AutoTokenizer

    tokenizer, encoder = AutoTokenizer.from_pretrained(out), AutoModel.from_pretrained(out)
    model = ObligationClassifier(encoder, int(encoder.config.hidden_size)).to(device)
    heads = torch.load(Path(out) / "heads.pt", map_location="cpu", weights_only=True)
    for name in ("facing", "importance", "family", "span"):
        getattr(model, name).load_state_dict(heads[name])
    return tokenizer, model.eval()


def metadata_payload(val_metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "base_model": BASE_MODEL, "base_revision": BASE_REVISION,
        "labels": {"facing": FACING_LABELS, "importance": IMPORTANCE_LABELS,
                   "family": FAMILY_LABELS, "span": SPAN_LABELS},
        "val_metrics": val_metrics,
    }


def run_fidelity_eval(tokenizer: Any, model: ObligationClassifier, device: torch.device,
                      args: argparse.Namespace) -> dict[str, Any]:
    examples = build_corpus_examples([args.eval_a, args.eval_b], args.sentences_eval, args.texts_eval)
    features = [tokenize_example(tokenizer, example) for example in examples]
    predictions = predict_features(model, features, device)
    metrics = metrics_from_predictions(features, predictions)
    print(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({"facing_confusion": facing_confusion(features, predictions)}, separators=(",", ":")))
    return metrics


def run_dry_run(args: argparse.Namespace) -> int:
    seed_everything(args.seed)
    tokenizer, model = WhitespaceTokenizer(), ObligationClassifier(StubEncoder(), hidden_size=8)
    corpus = build_corpus_examples(args.corpus, args.sentences_train, args.texts_train)[:2]
    features = [tokenize_example(tokenizer, e) for e in corpus + build_esco_examples(args.esco, 2)[:2]]
    batch = collate_features(features)
    outputs = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"])
    weights = {
        name: torch.ones(size)
        for name, size in (("facing", 2), ("importance", 3), ("family", len(FAMILY_LABELS)), ("span", len(SPAN_LABELS)))
    }
    loss = compute_loss(outputs, batch, weights)
    loss.backward()
    save_checkpoint(model, args.out, metadata_payload({"dry_run": True, "batch_size": len(features)}))
    print(json.dumps({
        "dry_run": True, "examples": len(features), "facing_logits": list(outputs["facing"].shape),
        "importance_logits": list(outputs["importance"].shape), "family_logits": list(outputs["family"].shape),
        "span_logits": list(outputs["span"].shape), "loss": float(loss.detach()),
    }, separators=(",", ":")))
    return 0


def run_training(args: argparse.Namespace, device: torch.device) -> dict[str, Any]:
    tokenizer, model = build_real_model(device)
    examples = build_corpus_examples(args.corpus, args.sentences_train, args.texts_train)
    train_examples, val_examples = split_examples(examples + build_esco_examples(args.esco, args.esco_max))
    if not train_examples:
        raise ValueError("training split is empty")
    train_features = [tokenize_example(tokenizer, example) for example in train_examples]
    val_features = [tokenize_example(tokenizer, example) for example in val_examples]
    weights = {name: class_weights([e[name] for e in train_examples if e[name] is not None], size)
               for name, size in (("facing", 2), ("importance", 3), ("family", len(FAMILY_LABELS)))}
    span_labels = [tag for feature in train_features
                   for tag, mask in zip(feature["tags"], feature["span_mask"]) if mask]
    weights["span"] = class_weights(span_labels, len(SPAN_LABELS))
    weight_tensors = {name: torch.tensor(values, dtype=torch.float32, device=device) for name, values in weights.items()}
    loader = torch.utils.data.DataLoader(
        train_features, batch_size=args.batch_size, shuffle=True,
        generator=torch.Generator().manual_seed(args.seed), collate_fn=collate_features,
    )
    # eps=1e-6: torch 2.13+cu130 corrupts fp32 params at the default 1e-8 on CUDA.
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, eps=1e-6)
    total_steps, warmup = max(1, args.epochs * len(loader)), max(1, int(0.1 * args.epochs * len(loader)))
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: (step + 1) / warmup if step < warmup
        else max(0.0, 1.0 - (step - warmup) / max(1, total_steps - warmup)),
    )
    best_state, best_metrics, best_facing_acc, best_epoch = None, None, -1.0, 0
    for epoch in range(args.epochs):
        model.train()
        encoder_frozen = epoch < args.freeze_encoder_epochs
        if encoder_frozen:
            model.encoder.eval()
        for name, parameter in model.named_parameters():
            parameter.requires_grad = not (encoder_frozen and name.startswith("encoder."))
        total_loss = 0.0
        for batch in loader:
            optimizer.zero_grad(set_to_none=True)
            outputs = model(input_ids=batch["input_ids"].to(device),
                            attention_mask=batch["attention_mask"].to(device))
            loss = compute_loss(outputs, {key: value.to(device) for key, value in batch.items()}, weight_tensors)
            if not torch.isfinite(loss):
                raise RuntimeError(
                    f"non-finite loss at epoch {epoch + 1} batch start; aborting (check data/precision)"
                )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            total_loss += float(loss.detach())
        epoch_metrics = metrics_from_predictions(val_features, predict_features(model, val_features, device))
        print(json.dumps(
            {"epoch": epoch + 1, "mean_loss": total_loss / max(1, len(loader)),
             "val_facing_acc": epoch_metrics["facing_acc"]},
            separators=(",", ":"),
        ))
        if epoch_metrics["facing_acc"] >= best_facing_acc:
            best_facing_acc, best_epoch = epoch_metrics["facing_acc"], epoch + 1
            best_metrics, best_state = epoch_metrics, copy.deepcopy(model.state_dict())
    if best_state is not None:
        model.load_state_dict(best_state)
    assert best_metrics is not None
    val_metrics = {**best_metrics, "best_epoch": best_epoch}
    save_checkpoint(model, args.out, metadata_payload(val_metrics))
    model.encoder.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    sanitize_tokenizer_config(args.out)
    return val_metrics


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="train-obligation-classifier", description=__doc__)
    for name, default in (
        ("--corpus", DEFAULT_CORPUS), ("--esco", DEFAULT_ESCO), ("--eval-a", DEFAULT_EVAL_A),
        ("--eval-b", DEFAULT_EVAL_B), ("--sentences-train", DEFAULT_SENTENCES_TRAIN),
        ("--texts-train", DEFAULT_TEXTS_TRAIN), ("--sentences-eval", DEFAULT_SENTENCES_EVAL),
        ("--texts-eval", DEFAULT_TEXTS_EVAL), ("--out", DEFAULT_OUT), ("--device", "auto"),
    ):
        parser.add_argument(name, default=default)
    for name, default in (
        ("--epochs", 10), ("--batch-size", 16), ("--seed", 13), ("--esco-max", 4000),
        ("--freeze-encoder-epochs", 2),
    ):
        parser.add_argument(name, type=int, default=default)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--skip-train", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.dry_run:
        return run_dry_run(args)
    device = resolve_device(args.device)
    try:
        if args.skip_train:
            run_fidelity_eval(*load_saved_model(args.out, device), device, args)
            return 0
        metrics = run_training(args, device)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"val_metrics": metrics}, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
