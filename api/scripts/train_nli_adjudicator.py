"""Train the scanner2 cross-encoder NLI adjudicator.

Input is a (evidence, hypothesis) pair encoded with the tokenizer's two-segment
``text_pair`` path, exactly as a cross-encoder expects.  The base model is
``cross-encoder/nli-deberta-v3-small``; its original three-way NLI head is
discarded and replaced with a fresh five-way linear head over the final
five-verdict label set.

Usage, from ``api/``::

    python scripts/train_nli_adjudicator.py
    python scripts/train_nli_adjudicator.py --skip-train --out models/scanner2/nli
    python scripts/train_nli_adjudicator.py --dry-run --out /tmp/nli

``--dry-run`` never downloads a model or tokenizer.
"""

from __future__ import annotations

import argparse
import contextlib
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

BASE_MODEL = "cross-encoder/nli-deberta-v3-small"
BASE_REVISION = "fa2804872c3b4bd748f38c0185cc85775361e735"

NLI_LABELS = ["supported", "partial", "conflicting", "not_evidenced", "unverifiable"]
LABEL_TO_INDEX = {label: index for index, label in enumerate(NLI_LABELS)}

DEFAULT_CORPUS = "data/scanner2_corpus/corpus_adjudication_pairs.json"
DEFAULT_OUT = "models/scanner2/nli"
MAX_LENGTH = 256


# ---------------------------------------------------------------------------
# Pure data helpers (importable without transformers)
# ---------------------------------------------------------------------------


def load_items(path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError(f"{path}: expected an object with an items list")
    return payload["items"]


def build_nli_examples(corpus_path: str | Path) -> list[dict[str, Any]]:
    """Turn labeled adjudication pairs into training examples."""

    examples: list[dict[str, Any]] = []
    for item in load_items(corpus_path):
        item_id = item.get("id")
        evidence = item.get("evidence")
        hypothesis = item.get("hypothesis")
        status = item.get("gold_status")
        if not isinstance(item_id, str) or not isinstance(evidence, str) or not isinstance(hypothesis, str):
            continue
        if not isinstance(status, str) or status not in LABEL_TO_INDEX:
            raise ValueError(f"{item_id}: unknown gold_status {status!r}")
        examples.append(
            {
                "id": item_id,
                "evidence": evidence,
                "hypothesis": hypothesis,
                "label": LABEL_TO_INDEX[status],
                "status": status,
                "category": item.get("category"),
            }
        )
    return examples


def stable_hash(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest(), 16)


def split_examples(examples: Sequence[dict[str, Any]], val_mod: int = 10) -> tuple[list, list]:
    train: list[dict[str, Any]] = []
    val: list[dict[str, Any]] = []
    for example in examples:
        (val if stable_hash(example["id"]) % val_mod == 0 else train).append(example)
    return train, val


def class_weights(labels: Sequence[int], num_classes: int) -> list[float]:
    """Inverse-sqrt-frequency weights normalized to mean 1."""

    counts = Counter(int(label) for label in labels)
    raw = [1.0 / math.sqrt(counts[i]) if counts.get(i, 0) > 0 else 1.0 for i in range(num_classes)]
    mean = sum(raw) / num_classes
    return [value / mean for value in raw]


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
    if device == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(device)


def amp_dtype(device: torch.device) -> torch.dtype | None:
    """Autocast dtype: bf16 on capable CUDA, else None for plain fp32."""

    if device.type == "cuda" and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return None


def _autocast(device: torch.device):
    """bf16 autocast when available; a no-op context for fp32."""

    dtype = amp_dtype(device)
    if dtype is None:
        return contextlib.nullcontext()
    return torch.autocast(device_type="cuda", dtype=dtype)


# ---------------------------------------------------------------------------
# Tokenization and batching
# ---------------------------------------------------------------------------


class WhitespaceTokenizer:
    """Trivial pair tokenizer used by ``--dry-run``; no downloads."""

    def __init__(self, vocab_size: int = 128) -> None:
        self.vocab_size = vocab_size

    def _ids(self, text: str) -> list[int]:
        ids = [101]
        for word in text.split():
            digest = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
            ids.append(3 + digest % (self.vocab_size - 4))
        ids.append(102)
        return ids

    def __call__(
        self,
        text: str,
        text_pair: str | None = None,
        truncation: bool = True,
        max_length: int = MAX_LENGTH,
        **_: Any,
    ) -> dict[str, list[int]]:
        ids = self._ids(text)
        if text_pair is not None:
            ids = ids[:-1] + [102] + self._ids(text_pair)
        if truncation and len(ids) > max_length:
            ids = ids[:max_length]
        return {"input_ids": ids, "attention_mask": [1] * len(ids)}


def tokenize_example(tokenizer: Any, example: Mapping[str, Any]) -> dict[str, Any]:
    encoded = tokenizer(
        example["evidence"],
        example["hypothesis"],
        truncation=True,
        max_length=MAX_LENGTH,
    )
    return {
        "id": example["id"],
        "input_ids": list(encoded["input_ids"]),
        "attention_mask": list(encoded["attention_mask"]),
        "label": example["label"],
        "status": example["status"],
    }


def collate_features(features: Sequence[Mapping[str, Any]]) -> dict[str, torch.Tensor]:
    width = max(len(feature["input_ids"]) for feature in features)
    return {
        "input_ids": torch.tensor(
            [list(feature["input_ids"]) + [0] * (width - len(feature["input_ids"])) for feature in features],
            dtype=torch.long,
        ),
        "attention_mask": torch.tensor(
            [list(feature["attention_mask"]) + [0] * (width - len(feature["attention_mask"])) for feature in features],
            dtype=torch.long,
        ),
        "label": torch.tensor([feature["label"] for feature in features], dtype=torch.long),
    }


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class StubEncoder(nn.Module):
    def __init__(self, vocab_size: int = 128, hidden_size: int = 8) -> None:
        super().__init__()
        self.embed = nn.Embedding(vocab_size, hidden_size)
        self.config = SimpleNamespace(hidden_size=hidden_size)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor | None = None):
        del attention_mask
        return SimpleNamespace(last_hidden_state=self.embed(input_ids))


class NliAdjudicator(nn.Module):
    """Mean-pooled base encoder plus a fresh five-verdict head."""

    def __init__(self, encoder: nn.Module, hidden_size: int) -> None:
        super().__init__()
        self.encoder = encoder
        self.classifier = nn.Linear(hidden_size, len(NLI_LABELS))

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        hidden = outputs.last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1.0)
        return self.classifier(pooled)


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def predict_features(
    model: nn.Module,
    features: Sequence[Mapping[str, Any]],
    device: torch.device,
    batch_size: int = 32,
) -> list[int]:
    model.eval()
    predictions: list[int] = []
    with torch.no_grad():
        for start in range(0, len(features), batch_size):
            batch = collate_features(features[start : start + batch_size])
            logits = model(
                input_ids=batch["input_ids"].to(device),
                attention_mask=batch["attention_mask"].to(device),
            )
            predictions.extend(logits.argmax(dim=-1).cpu().tolist())
    return predictions


def compute_metrics(gold: Sequence[int], predicted: Sequence[int]) -> dict[str, Any]:
    size = len(NLI_LABELS)
    confusion = [[0] * size for _ in range(size)]
    for gold_label, predicted_label in zip(gold, predicted):
        confusion[gold_label][predicted_label] += 1
    accuracy = 0.0 if not gold else sum(g == p for g, p in zip(gold, predicted)) / len(gold)
    predicted_supported = sum(predicted_label == LABEL_TO_INDEX["supported"] for predicted_label in predicted)
    false_supported = sum(
        predicted_label == LABEL_TO_INDEX["supported"] and gold_label != LABEL_TO_INDEX["supported"]
        for gold_label, predicted_label in zip(gold, predicted)
    )
    return {
        "acc": accuracy,
        "confusion": confusion,
        "false_supported_rate": false_supported / predicted_supported if predicted_supported else 0.0,
    }


# ---------------------------------------------------------------------------
# Training and entry points
# ---------------------------------------------------------------------------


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


def build_real_model(device: torch.device) -> tuple[Any, NliAdjudicator]:
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    encoder = AutoModel.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    model = NliAdjudicator(encoder, int(encoder.config.hidden_size)).to(device)
    return tokenizer, model


def load_saved_model(out: str | Path, device: torch.device) -> tuple[Any, NliAdjudicator]:
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(out)
    encoder = AutoModel.from_pretrained(out)
    model = NliAdjudicator(encoder, int(encoder.config.hidden_size)).to(device)
    heads = torch.load(Path(out) / "heads.pt", map_location="cpu", weights_only=True)
    model.classifier.load_state_dict(heads["classifier"])
    model.eval()
    return tokenizer, model


def metadata_payload(val_metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "base_model": BASE_MODEL,
        "base_revision": BASE_REVISION,
        "labels": NLI_LABELS,
        "val_metrics": val_metrics,
        "base_head": "replaced-3way-nli",
    }


def save_checkpoint(model: NliAdjudicator, out: str | Path, metadata: dict[str, Any]) -> None:
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    torch.save({"classifier": model.classifier.state_dict()}, target / "heads.pt")
    (target / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def evaluate(
    tokenizer: Any,
    model: NliAdjudicator,
    device: torch.device,
    corpus: str,
) -> dict[str, Any]:
    _, val_examples = split_examples(build_nli_examples(corpus))
    features = [tokenize_example(tokenizer, example) for example in val_examples]
    predictions = predict_features(model, features, device)
    metrics = compute_metrics([feature["label"] for feature in features], predictions)
    print(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")))
    return metrics


def run_dry_run(args: argparse.Namespace) -> int:
    seed_everything(args.seed)
    tokenizer = WhitespaceTokenizer()
    model = NliAdjudicator(StubEncoder(), hidden_size=8)
    examples = build_nli_examples(args.corpus)[:4]
    features = [tokenize_example(tokenizer, example) for example in examples]
    batch = collate_features(features)
    logits = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"])
    loss = F.cross_entropy(logits, batch["label"])
    loss.backward()
    save_checkpoint(
        model,
        args.out,
        metadata_payload({"dry_run": True, "batch_size": len(features), "loss": float(loss.detach())}),
    )
    print(
        json.dumps(
            {
                "dry_run": True,
                "examples": len(features),
                "logits": list(logits.shape),
                "loss": float(loss.detach()),
            },
            separators=(",", ":"),
        )
    )
    return 0


def run_training(args: argparse.Namespace, device: torch.device) -> dict[str, Any]:
    tokenizer, model = build_real_model(device)
    train_examples, val_examples = split_examples(build_nli_examples(args.corpus))
    if not train_examples:
        raise ValueError("training split is empty")

    weights = torch.tensor(
        class_weights([example["label"] for example in train_examples], len(NLI_LABELS)),
        dtype=torch.float32,
        device=device,
    )
    train_features = [tokenize_example(tokenizer, example) for example in train_examples]
    val_features = [tokenize_example(tokenizer, example) for example in val_examples]

    generator = torch.Generator()
    generator.manual_seed(args.seed)
    loader = torch.utils.data.DataLoader(
        train_features,
        batch_size=args.batch_size,
        shuffle=True,
        generator=generator,
        collate_fn=collate_features,
    )
    # eps=1e-6: torch 2.13+cu130 corrupts fp32 params at the default 1e-8 on CUDA.
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, eps=1e-6)
    total_steps = max(1, args.epochs * len(loader))
    warmup = max(1, int(total_steps * 0.1))

    def schedule(step: int) -> float:
        if step < warmup:
            return (step + 1) / warmup
        return max(0.0, 1.0 - (step - warmup) / max(1, total_steps - warmup))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, schedule)

    for epoch in range(args.epochs):
        model.train()
        loss = torch.tensor(0.0)
        for batch in loader:
            optimizer.zero_grad(set_to_none=True)
            with _autocast(device):
                logits = model(
                    input_ids=batch["input_ids"].to(device),
                    attention_mask=batch["attention_mask"].to(device),
                )
                loss = F.cross_entropy(logits, batch["label"].to(device), weight=weights)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
        print(json.dumps({"epoch": epoch + 1, "loss": float(loss.detach())}, separators=(",", ":")))

    predictions = predict_features(model, val_features, device)
    val_metrics = compute_metrics([feature["label"] for feature in val_features], predictions)
    save_checkpoint(model, args.out, metadata_payload(val_metrics))
    model.encoder.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    sanitize_tokenizer_config(args.out)
    return val_metrics


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="train-nli-adjudicator",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--corpus", default=DEFAULT_CORPUS)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--device", default="auto")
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
            tokenizer, model = load_saved_model(args.out, device)
            evaluate(tokenizer, model, device, args.corpus)
            return 0
        metrics = run_training(args, device)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"val_metrics": metrics}, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
