import json
import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


merge_sweep = _load_script("merge_benefit_sweep")

FLEXIBLE = "Our team offers flexible hybrid work."
UNTOUCHED = "An untouched sentence outside the sweep."


def _write_envelope(path: Path, kind: str, items: list[dict[str, Any]]) -> None:
    path.write_text(
        json.dumps(
            {
                "version": "scanner2-corpus-v1",
                "kind": kind,
                "source": "test-fixture",
                "count": len(items),
                "items": items,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )


def _span(text: str, phrase: str, confidence: float = 0.7) -> dict[str, Any]:
    start = text.index(phrase)
    return {
        "text": phrase,
        "start": start,
        "end": start + len(phrase),
        "confidence": confidence,
    }


def _sentence(sentence_id: str, jd_index: int, text: str) -> dict[str, Any]:
    return {
        "id": sentence_id,
        "jd_index": jd_index,
        "sentence": text,
        "start": 0,
        "end": len(text),
        "section_heading": None,
        "section_hint": None,
    }


def _label(
    sentence_id: str,
    *,
    candidate_facing: bool = False,
    confidence: float = 0.85,
    importance: str = "unknown",
    family: str = "other",
    concept_spans: list[dict[str, Any]] | None = None,
    constraint_spans: list[dict[str, Any]] | None = None,
    relation_hint: str | None = None,
) -> dict[str, Any]:
    return {
        "id": sentence_id,
        "candidate_facing": candidate_facing,
        "confidence": confidence,
        "importance": importance,
        "family": family,
        "concept_spans": concept_spans or [],
        "constraint_spans": constraint_spans or [],
        "relation_hint": relation_hint,
    }


def _sweep(
    sentence_id: str,
    *,
    candidate_facing: bool,
    importance: str = "unknown",
    family: str = "benefit",
    confidence: float = 0.9,
) -> dict[str, Any]:
    return {
        "id": sentence_id,
        "candidate_facing": candidate_facing,
        "importance": importance,
        "family": family,
        "confidence": confidence,
    }


def _build_fixture(root: Path) -> dict[str, Path]:
    corpus_path = root / "corpus_sentence_labels.json"
    _write_envelope(
        corpus_path,
        "sentence_labels",
        [
            _label("jd-0001-01"),
            _label(
                "jd-0001-02",
                candidate_facing=True,
                confidence=0.7,
                family="benefit",
                concept_spans=[_span(FLEXIBLE, "flexible hybrid work")],
                relation_hint="examples",
            ),
            _label(
                "jd-0001-03",
                confidence=0.9,
                concept_spans=[_span(UNTOUCHED, "untouched sentence")],
            ),
        ],
    )

    labels_path = root / "benefit_sweep_labels.json"
    _write_envelope(
        labels_path,
        "sentence_labels",
        [
            _sweep(
                "jd-0001-01",
                candidate_facing=True,
                importance="preferred",
                family="benefit",
                confidence=0.93,
            ),
            _sweep("jd-0001-02", candidate_facing=False, confidence=0.95),
        ],
    )

    _write_envelope(
        root / "jd_sentences_train.json",
        "jd_sentences",
        [
            _sentence("jd-0001-01", 1, FLEXIBLE),
            _sentence("jd-0001-02", 2, FLEXIBLE),
            _sentence("jd-0001-03", 3, UNTOUCHED),
        ],
    )
    _write_envelope(
        root / "jd_texts_train.json",
        "jd_texts",
        [
            {"jd_index": 1, "text": FLEXIBLE},
            {"jd_index": 2, "text": FLEXIBLE},
            {"jd_index": 3, "text": UNTOUCHED},
        ],
    )
    return {
        "labels": labels_path,
        "corpus": corpus_path,
        "root": root,
    }


def _by_id(path: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {item["id"]: item for item in payload["items"]}


def _keys(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [item["id"] for item in payload["items"]]


def test_family_and_facing_updated(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)

    summary = merge_sweep.run(fixture["labels"], fixture["corpus"])

    assert summary["validation"] == "all_passed"
    assert summary["updated"] == 2
    assert _keys(fixture["corpus"]) == ["jd-0001-01", "jd-0001-02", "jd-0001-03"]

    item = _by_id(fixture["corpus"])["jd-0001-01"]
    assert item["candidate_facing"] is True
    assert item["importance"] == "preferred"
    assert item["family"] == "benefit"
    assert item["confidence"] == 0.93


def test_spans_dropped_when_excluded(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _by_id(fixture["corpus"])["jd-0001-02"]
    assert before["concept_spans"]

    summary = merge_sweep.run(fixture["labels"], fixture["corpus"])

    assert summary["spans_dropped_on_exclusion"] == 1
    item = _by_id(fixture["corpus"])["jd-0001-02"]
    assert item["candidate_facing"] is False
    assert item["concept_spans"] == []
    assert item["constraint_spans"] == []
    assert item["relation_hint"] == "examples"


def test_untouched_items_unchanged(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _by_id(fixture["corpus"])["jd-0001-03"]
    before_bytes = json.dumps(
        before, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")

    merge_sweep.run(fixture["labels"], fixture["corpus"])

    after = _by_id(fixture["corpus"])["jd-0001-03"]
    after_bytes = json.dumps(
        after, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    assert after_bytes == before_bytes
    assert before_bytes in fixture["corpus"].read_bytes()


def test_atomic_on_validation_failure(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    bad_labels = tmp_path / "bad_benefit_sweep_labels.json"
    _write_envelope(
        bad_labels,
        "sentence_labels",
        [_sweep("jd-0001-01", candidate_facing=True, family="not_a_family")],
    )
    original = fixture["corpus"].read_bytes()

    with pytest.raises(merge_sweep.MergeError) as caught:
        merge_sweep.run(bad_labels, fixture["corpus"])

    assert caught.value.summary is not None
    assert caught.value.summary["validation"] == "FAILED"
    assert "jd-0001-01" in caught.value.summary["failures"]
    assert fixture["corpus"].read_bytes() == original
