from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import random
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


review = _load_script("build_review_page")


def _write_envelope(path: Path, items: list[dict[str, Any]]) -> Path:
    path.write_text(
        json.dumps({"version": "scanner2-corpus-v1", "kind": "test", "count": len(items), "items": items}),
        encoding="utf-8",
    )
    return path


def _label(label_id: str, candidate_facing: bool, concept_spans: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "id": label_id,
        "candidate_facing": candidate_facing,
        "confidence": 0.8,
        "importance": "required",
        "family": "technical_skill",
        "concept_spans": concept_spans or [],
        "constraint_spans": [],
        "relation_hint": None,
    }


def _pair(pair_id: str, category: str, gold_status: str = "supported") -> dict[str, Any]:
    return {
        "id": pair_id,
        "hypothesis": "The candidate has demonstrated experience with Docker.",
        "evidence": "Implemented Docker in a production system.",
        "gold_status": gold_status,
        "gold_quote": "Implemented Docker",
        "category": category,
    }


def test_sampling_deterministic() -> None:
    labels = [_label(f"label-{index:03d}", index % 2 == 0) for index in range(60)]
    pairs = [_pair(f"pair-{index:03d}", ("real", "synth", "direct_supported")[index % 3]) for index in range(60)]
    evals = [_label(f"eval-{index:03d}", index % 2 == 0) for index in range(40)]

    def sample() -> tuple[list[str], dict[str, list[str]], list[str]]:
        rng = random.Random(7)
        sentences = review.sample_sentence_labels(labels, 20, rng)
        pair_sample = review.sample_adjudication_pairs(pairs, 12, rng)
        eval_sample = review.sample_eval_labels(evals, 10, rng)
        return (
            [item["id"] for item in sentences],
            {name: [item["id"] for item in items] for name, items in pair_sample.items()},
            [item["id"] for item in eval_sample],
        )

    assert sample() == sample()


def test_sampling_respects_counts() -> None:
    labels = [
        _label(
            f"label-{index:03d}",
            index < 60,
            [{"text": "Docker", "start": 0, "end": 6}] if index < 60 else [],
        )
        for index in range(100)
    ]
    pairs = [_pair(f"pair-{index:03d}", ("real", "synth", "direct_supported")[index % 3]) for index in range(60)]

    rng = random.Random(7)
    sentences = review.sample_sentence_labels(labels, 20, rng)
    assert len(sentences) == 20
    assert sum(1 for item in sentences if item["candidate_facing"]) == 12
    assert sum(1 for item in sentences if not item["candidate_facing"]) == 8

    pair_sample = review.sample_adjudication_pairs(pairs, 12, rng)
    assert len(pair_sample["real"]) == 4
    assert len(pair_sample["synth"]) == 4
    assert len(pair_sample["adversarial"]) == 4
    assert len(review.sample_eval_labels(labels, 7, rng)) == 7


def _build_fixture(tmp_path: Path) -> str:
    text = "Intro paragraph. We need Docker skills today. Outro paragraph."
    sentence = "We need Docker skills today."
    sentence_start = text.index(sentence)
    sentence_end = sentence_start + len(sentence)
    concept_start = text.index("Docker")
    constraint_start = text.index("today")

    labels = [
        _label(
            "jd-0001-01",
            True,
            [{"text": "Docker", "start": concept_start, "end": concept_start + len("Docker")}],
        )
        | {
            "constraint_spans": [
                {"kind": "geographic", "text": "today", "start": constraint_start, "end": constraint_start + 5}
            ]
        }
    ]
    sentences = [
        {
            "id": "jd-0001-01",
            "jd_index": 1,
            "sentence": sentence,
            "start": sentence_start,
            "end": sentence_end,
        }
    ]
    texts = [{"jd_index": 1, "text": text}]

    escaped_text = "Second intro. Use <b>x</b> carefully. Second outro."
    escaped_sentence = "Use <b>x</b> carefully."
    escaped_start = escaped_text.index(escaped_sentence)
    escaped_labels = [
        _label("jd-0001-02", False),
    ]
    escaped_sentences = [
        {
            "id": "jd-0001-02",
            "jd_index": 2,
            "sentence": escaped_sentence,
            "start": escaped_start,
            "end": escaped_start + len(escaped_sentence),
        }
    ]
    escaped_texts = [{"jd_index": 2, "text": escaped_text}]

    all_labels = labels + escaped_labels
    all_sentences = sentences + escaped_sentences
    all_texts = texts + escaped_texts

    pairs = [
        _pair("pair-R-0001", "real", "supported"),
        _pair("pair-S-0001", "synth", "partial"),
        _pair("adv-0001", "negated", "conflicting"),
    ]

    eval_a = [_label("jd-9001-01", True)]
    eval_b = [_label("jd-9002-01", False)]
    eval_sentences = [
        {
            "id": "jd-9001-01",
            "jd_index": 9001,
            "sentence": "Docker experience is required.",
            "start": 0,
            "end": len("Docker experience is required."),
        },
        {
            "id": "jd-9002-01",
            "jd_index": 9002,
            "sentence": "Great team player.",
            "start": 0,
            "end": len("Great team player."),
        },
    ]
    eval_texts = [
        {"jd_index": 9001, "text": "Docker experience is required."},
        {"jd_index": 9002, "text": "Great team player."},
    ]

    return review.build_review(
        labels_path=_write_envelope(tmp_path / "labels.json", all_labels),
        sentences_path=_write_envelope(tmp_path / "sentences.json", all_sentences),
        texts_path=_write_envelope(tmp_path / "texts.json", all_texts),
        pairs_path=_write_envelope(tmp_path / "pairs.json", pairs),
        eval_labels_paths=(
            _write_envelope(tmp_path / "eval_a.json", eval_a),
            _write_envelope(tmp_path / "eval_b.json", eval_b),
        ),
        eval_sentences_path=_write_envelope(tmp_path / "eval_sentences.json", eval_sentences),
        eval_texts_path=_write_envelope(tmp_path / "eval_texts.json", eval_texts),
        seed=7,
        sentence_count=2,
        pair_count=3,
        eval_count=1,
    )


def test_page_contains_items(tmp_path: Path) -> None:
    page = _build_fixture(tmp_path)

    assert "jd-0001-01" in page
    assert "pair-R-0001" in page
    assert "jd-9001-01" in page or "jd-9002-01" in page
    assert 'class="export-btn"' in page
    assert "Export decisions" in page
    assert "scanner2_review_decisions.json" in page
    assert '<mark class="concept">Docker</mark>' in page
    assert html.escape("Use <b>x</b> carefully.") in page
    assert "eval-tag" in page


def test_page_escapes_html(tmp_path: Path) -> None:
    page = _build_fixture(tmp_path)

    assert "<b>x</b>" not in page
    assert "&lt;b&gt;x&lt;/b&gt;" in page


# SHA-256 of the sample-mode page produced by the pre-extensions generator for
# the fixture above.  The corrections work is additive, so this snapshot must
# never move.
EXPECTED_SAMPLE_SHA256 = "705ef720cd755603b142ad0cf40a4281fc2ca5d569c4af29a7ea514bffa99cb6"


def _build_corrections_fixture(tmp_path: Path) -> str:
    text = "Intro paragraph. We offer Docker training today. Outro paragraph."
    sentence = "We offer Docker training today."
    sentence_start = text.index(sentence)
    sentence_end = sentence_start + len(sentence)
    concept_start = text.index("Docker")
    concept_span = {
        "text": "Docker",
        "start": concept_start,
        "end": concept_start + len("Docker"),
    }

    correction_ids = [f"jd-0001-{index:02d}" for index in range(1, 16)]
    train_ids = correction_ids[:-1]
    eval_id = correction_ids[-1]

    sweep_labels = [
        {
            "id": "jd-0038-52",
            "candidate_facing": False,
            "importance": "unknown",
            "family": "benefit",
            "confidence": 0.55,
        },
        {
            "id": "jd-0055-01",
            "candidate_facing": False,
            "importance": "unknown",
            "family": "benefit",
            "confidence": 0.9,
        },
        {
            "id": "jd-0007-25",
            "candidate_facing": True,
            "importance": "required",
            "family": "eligibility",
            "confidence": 0.55,
        },
        {
            "id": "jd-0015-56",
            "candidate_facing": True,
            "importance": "required",
            "family": "eligibility",
            "confidence": 0.6,
        },
        {
            "id": "jd-0012-02",
            "candidate_facing": False,
            "importance": "unknown",
            "family": "company_info",
            "confidence": 0.97,
        },
        {
            "id": "jd-0050-44",
            "candidate_facing": False,
            "importance": "unknown",
            "family": "process",
            "confidence": 0.97,
        },
    ]
    sweep_ids = [entry["id"] for entry in sweep_labels]
    old_labels = {
        "jd-0038-52": ("other", False),
        "jd-0055-01": ("other", False),
        "jd-0007-25": ("eligibility", True),
        "jd-0015-56": ("other", False),
        "jd-0012-02": ("other", False),
        "jd-0050-44": ("other", False),
    }
    sweep_tasks = [
        {
            "id": entry["id"],
            "sentence": sentence,
            "current_family": old_labels[entry["id"]][0],
            "current_facing": old_labels[entry["id"]][1],
        }
        for entry in sweep_labels
    ]

    train_labels = [
        _label(item_id, False, [concept_span]) | {"family": "company_info"}
        for item_id in train_ids
    ]
    train_labels.extend(
        _label(item_id, False, [concept_span]) | {"family": "other"}
        for item_id in sweep_ids
    )
    train_sentences = [
        {
            "id": item_id,
            "jd_index": 1,
            "sentence": sentence,
            "start": sentence_start,
            "end": sentence_end,
        }
        for item_id in train_ids + sweep_ids
    ]
    train_texts = [{"jd_index": 1, "text": text}]

    eval_labels = [
        _label(eval_id, False, [concept_span]) | {"family": "company_info"}
    ]
    eval_sentence = "Docker experience is required."
    eval_sentences = [
        {
            "id": eval_id,
            "jd_index": 9001,
            "sentence": eval_sentence,
            "start": 0,
            "end": len(eval_sentence),
        }
    ]
    eval_texts = [{"jd_index": 9001, "text": eval_sentence}]

    corrections = {
        "version": "scanner2-corrections-v1",
        "sentence_labels": [
            {"id": item_id, "family": "benefit"} for item_id in train_ids
        ]
        + [{"id": eval_id, "split": "eval", "family": "benefit"}],
        "adjudication_pairs": [
            {"id": "pair-S-1200", "gold_status": "partial"},
            {"id": "pair-S-1592", "gold_status": "not_evidenced"},
        ],
    }
    corrections_path = tmp_path / "review_corrections.json"
    corrections_path.write_text(json.dumps(corrections), encoding="utf-8")

    pairs = [
        _pair("pair-S-1200", "synth", "supported"),
        _pair("pair-S-1592", "synth", "supported"),
    ]

    return review.build_corrections(
        corrections_path=corrections_path,
        labels_path=_write_envelope(tmp_path / "labels.json", train_labels),
        sentences_path=_write_envelope(tmp_path / "sentences.json", train_sentences),
        texts_path=_write_envelope(tmp_path / "texts.json", train_texts),
        pairs_path=_write_envelope(tmp_path / "pairs.json", pairs),
        eval_labels_paths=(
            _write_envelope(tmp_path / "eval_a.json", eval_labels),
            _write_envelope(tmp_path / "eval_b.json", []),
        ),
        eval_sentences_path=_write_envelope(
            tmp_path / "eval_sentences.json", eval_sentences
        ),
        eval_texts_path=_write_envelope(tmp_path / "eval_texts.json", eval_texts),
        sweep_labels_path=_write_envelope(
            tmp_path / "sweep_labels.json", sweep_labels
        ),
        sweep_tasks_path=_write_envelope(tmp_path / "sweep_tasks.json", sweep_tasks),
    )


def test_corrections_mode_contains_correction(tmp_path: Path) -> None:
    page = _build_corrections_fixture(tmp_path)

    assert "family: benefit" in page
    assert "now labeled not candidate-facing/benefit" in page
    assert "pair-S-1200" in page
    assert "pair-S-1592" in page
    assert "corrected to partial" in page
    assert "corrected to not_evidenced" in page
    assert "Relabeled other/not candidate-facing->eligibility/candidate-facing" in page
    assert "Relabeled eligibility/candidate-facing->eligibility/candidate-facing" in page


def test_corrections_mode_sections(tmp_path: Path) -> None:
    page = _build_corrections_fixture(tmp_path)

    assert "<h2>Direct review corrections (15)</h2>" in page
    assert "<h2>Sweep relabels (sample of 220)</h2>" in page
    assert "<h2>Recording decisions</h2>" in page


def test_sample_mode_unchanged(tmp_path: Path) -> None:
    page = _build_fixture(tmp_path)

    assert hashlib.sha256(page.encode("utf-8")).hexdigest() == EXPECTED_SAMPLE_SHA256
