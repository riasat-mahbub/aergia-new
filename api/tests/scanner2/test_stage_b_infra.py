import importlib.util
import json
import sqlite3
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


export_jd_sentences = _load_script("export_jd_sentences")
validate_sentence_labels = _load_script("validate_sentence_labels")


def _make_db(path: Path, texts: list[str]) -> Path:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE applications (id TEXT, job_description TEXT, created_at TEXT)"
        )
        for index, text in enumerate(texts):
            connection.execute(
                "INSERT INTO applications VALUES (?, ?, ?)",
                (f"app-{index}", text, f"2026-01-{index + 1:02d} 00:00:00"),
            )
        connection.commit()
    finally:
        connection.close()
    return path


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sentences_by_id(path: Path) -> dict[str, dict]:
    return {item["id"]: item for item in _read(path)["items"]}


def _texts_by_jd(path: Path) -> dict[int, str]:
    return {item["jd_index"]: item["text"] for item in _read(path)["items"]}


def _export_single(tmp_path: Path, text: str) -> tuple[Path, Path, Path]:
    db = _make_db(tmp_path / "corpus.db", [text])
    out_dir = tmp_path / "corpus"
    export_jd_sentences.export_corpus(db, out_dir, holdout=0)
    return (
        out_dir / "jd_sentences_train.json",
        out_dir / "jd_texts_train.json",
        out_dir,
    )


def _label(sentence_item: dict, **overrides) -> dict:
    item = {
        "id": sentence_item["id"],
        "candidate_facing": True,
        "confidence": 0.8,
        "importance": "required",
        "family": "technical_skill",
        "concept_spans": [],
        "constraint_spans": [],
        "relation_hint": None,
    }
    item.update(overrides)
    return item


def _validate(
    items: list[dict],
    sentences_path: Path,
    texts_path: Path,
) -> dict:
    _, report = validate_sentence_labels.validate_labels(
        {"items": items},
        _read(sentences_path),
        _read(texts_path),
    )
    return report


def test_export_splits_and_dedup(tmp_path: Path) -> None:
    duplicate = "Alpha sentence one. Alpha sentence two."
    db = _make_db(
        tmp_path / "corpus.db",
        [
            duplicate,
            "Bravo sentence.",
            "Charlie sentence.",
            duplicate,
            "   ",
            "Delta sentence.",
        ],
    )
    out_dir = tmp_path / "corpus"

    summary = export_jd_sentences.export_corpus(db, out_dir, holdout=1)

    assert summary["train_jds"] == 3
    assert summary["eval_jds"] == 1
    assert summary["duplicate_jds"] == 1

    for split in ("train", "eval"):
        sentences = _read(out_dir / f"jd_sentences_{split}.json")
        texts = _texts_by_jd(out_dir / f"jd_texts_{split}.json")
        assert sentences["kind"] == "jd_sentences"
        assert sentences["count"] == len(sentences["items"])
        for item in sentences["items"]:
            full_text = texts[item["jd_index"]]
            assert item["sentence"] == full_text[item["start"] : item["end"]]
        assert all("   " not in item["sentence"] for item in sentences["items"])


def test_sentence_cap(tmp_path: Path) -> None:
    long_jd = "\n".join(f"Sentence number {index} is here." for index in range(200))
    db = _make_db(tmp_path / "corpus.db", [long_jd])
    out_dir = tmp_path / "corpus"

    summary = export_jd_sentences.export_corpus(db, out_dir, holdout=0)

    assert summary["truncated_sentences"] > 0
    assert summary["train_sentences"] == 120
    sentences = _read(out_dir / "jd_sentences_train.json")
    assert len(sentences["items"]) <= 120


def test_validator_accepts_good_label(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    start = text.index("Python")
    item = _label(
        sentence_item,
        concept_spans=[
            {
                "text": "Python",
                "start": start,
                "end": start + len("Python"),
                "confidence": 0.9,
                "esco_id": None,
                "esco_label": None,
            }
        ],
    )

    report = _validate([item], sentences_path, texts_path)

    assert report == {"total": 1, "accepted": 1, "rejected": 0, "errors": {}}


def test_validator_rejects_bad_offsets(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    start = text.index("Python")
    item = _label(
        sentence_item,
        concept_spans=[
            {
                "text": "Python",
                "start": start + 1,
                "end": start + 1 + len("Python"),
                "confidence": 0.9,
                "esco_id": None,
                "esco_label": None,
            }
        ],
    )

    report = _validate([item], sentences_path, texts_path)

    assert report["accepted"] == 0
    assert report["errors"] == {"concept_span_mismatch": 1}


def test_validator_rejects_invalid_enum(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    item = _label(sentence_item, importance="banana")

    report = _validate([item], sentences_path, texts_path)

    assert report["accepted"] == 0
    assert report["errors"] == {"invalid_enum": 1}


def test_validator_unknown_id(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    item = _label({"id": "jd-9999-01"})

    report = _validate([item], sentences_path, texts_path)

    assert report["accepted"] == 0
    assert report["errors"] == {"unknown_id": 1}


def test_validator_accepts_substring_span(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    item = _label(
        sentence_item,
        concept_spans=[
            {
                "text": "Python",
                "confidence": 0.9,
                "esco_id": None,
                "esco_label": None,
            }
        ],
    )
    labels_path = tmp_path / "labels.json"
    out_path = tmp_path / "accepted.json"
    labels_path.write_text(json.dumps({"items": [item]}), encoding="utf-8")

    report = validate_sentence_labels.run(
        labels_path, sentences_path, texts_path, out_path=out_path
    )

    start = text.index("Python")
    assert report == {"total": 1, "accepted": 1, "rejected": 0, "errors": {}}
    written = _read(out_path)["items"][0]["concept_spans"][0]
    assert written["start"] == start
    assert written["end"] == start + len("Python")


def test_validator_rejects_missing_substring(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    item = _label(
        sentence_item,
        concept_spans=[
            {
                "text": "Rust",
                "confidence": 0.9,
                "esco_id": None,
                "esco_label": None,
            }
        ],
    )

    report = _validate([item], sentences_path, texts_path)

    assert report["accepted"] == 0
    assert report["errors"] == {"span_text_not_found": 1}


def test_validator_defaults_span_confidence(tmp_path: Path) -> None:
    text = "We require Python and SQL experience."
    sentences_path, texts_path, _ = _export_single(tmp_path, text)
    sentence_item = _read(sentences_path)["items"][0]
    item = _label(
        sentence_item,
        confidence=0.8,
        concept_spans=[{"text": "Python"}],
    )
    labels_path = tmp_path / "labels.json"
    out_path = tmp_path / "accepted.json"
    labels_path.write_text(json.dumps({"items": [item]}), encoding="utf-8")

    report = validate_sentence_labels.run(
        labels_path, sentences_path, texts_path, out_path=out_path
    )

    assert report == {"total": 1, "accepted": 1, "rejected": 0, "errors": {}}
    written = _read(out_path)["items"][0]["concept_spans"][0]
    assert written["confidence"] == 0.8
