import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
AGILE_QUOTE = "Studied agile development principles in a certification course"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


apply_corrections = _load_script("apply_review_corrections")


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


def _label(
    sentence_id: str,
    *,
    candidate_facing: bool = False,
    confidence: float = 0.9,
    family: str = "other",
    concept_spans: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": sentence_id,
        "candidate_facing": candidate_facing,
        "confidence": confidence,
        "importance": "unknown",
        "family": family,
        "concept_spans": concept_spans or [],
        "constraint_spans": [],
        "relation_hint": None,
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


def _corrections() -> dict[str, Any]:
    return {
        "version": "scanner2-corrections-v1",
        "source": "test-fixture",
        "sentence_labels": [
            {"id": "jd-0014-23", "family": "benefit", "importance": "required"},
            {
                "id": "jd-0020-15",
                "candidate_facing": True,
                "family": "eligibility",
                "confidence": 0.6,
            },
            {
                "id": "jd-0048-14",
                "remove_concept_spans_matching": ["software delivery lifecycle"],
            },
            {"id": "jd-0002-33", "split": "eval", "family": "benefit"},
        ],
        "adjudication_pairs": [
            {"id": "pair-S-1200", "gold_status": "partial"},
            {"id": "pair-S-1592", "gold_status": "not_evidenced"},
        ],
    }


def _build_fixture(root: Path) -> Path:
    mentorship = "Mentorship from experienced engineers committed to your growth."
    headquarters = (
        "We are headquartered in Bedford Nova Scotia with international offices "
        "in Scotland and the United States."
    )
    delivery = (
        "You'll help build the foundations for GitLab's agentic AI experiences: "
        "the platform that lets AI agents work across the whole software delivery "
        "lifecycle, not just write code."
    )
    untouched = "An untouched sentence that review did not correct."
    rewards = "Our Total Rewards package reflects the investments we make in our colleagues."
    extra = "Another eval sentence that review did not correct."

    _write_envelope(
        root / "corpus_sentence_labels.json",
        "sentence_labels",
        [
            _label("jd-0014-23"),
            _label("jd-0020-15", confidence=0.95),
            _label(
                "jd-0048-14",
                candidate_facing=True,
                confidence=0.7,
                family="responsibility",
                concept_spans=[
                    _span(
                        delivery,
                        "build the foundations for GitLab's agentic AI experiences",
                        0.8,
                    ),
                    _span(delivery, "software delivery lifecycle", 0.7),
                ],
            ),
            _label("jd-7777-01"),
        ],
    )
    _write_envelope(
        root / "accepted_labels_eval_a.json",
        "sentence_labels",
        [_label("jd-0002-33", confidence=0.95)],
    )
    _write_envelope(
        root / "accepted_labels_eval_b.json",
        "sentence_labels",
        [_label("jd-8888-01")],
    )
    _write_envelope(
        root / "jd_sentences_train.json",
        "jd_sentences",
        [
            _sentence("jd-0014-23", 1, mentorship),
            _sentence("jd-0020-15", 2, headquarters),
            _sentence("jd-0048-14", 3, delivery),
            _sentence("jd-7777-01", 4, untouched),
        ],
    )
    _write_envelope(
        root / "jd_texts_train.json",
        "jd_texts",
        [
            {"jd_index": 1, "text": mentorship},
            {"jd_index": 2, "text": headquarters},
            {"jd_index": 3, "text": delivery},
            {"jd_index": 4, "text": untouched},
        ],
    )
    _write_envelope(
        root / "jd_sentences_eval.json",
        "jd_sentences",
        [
            _sentence("jd-0002-33", 1, rewards),
            _sentence("jd-8888-01", 2, extra),
        ],
    )
    _write_envelope(
        root / "jd_texts_eval.json",
        "jd_texts",
        [
            {"jd_index": 1, "text": rewards},
            {"jd_index": 2, "text": extra},
        ],
    )
    _write_envelope(
        root / "corpus_adjudication_pairs.json",
        "adjudication_pairs_labeled",
        [
            {
                "id": "pair-S-1200",
                "hypothesis": "The candidate has demonstrated experience with agile development principles.",
                "evidence": (
                    "Studied agile development principles in a certification course "
                    "but have not worked on a Scrum team."
                ),
                "gold_status": "unverifiable",
                "gold_quote": None,
                "category": "synth",
            },
            {
                "id": "pair-S-1592",
                "hypothesis": "The candidate has demonstrated experience with DataDog.",
                "evidence": (
                    "Skills: DataDog dashboard basics from a two-hour vendor workshop, "
                    "plus Excel reporting."
                ),
                "gold_status": "partial",
                "gold_quote": "DataDog dashboard basics from a two-hour vendor workshop",
                "category": "synth",
            },
            {
                "id": "pair-X-0001",
                "hypothesis": "The candidate has demonstrated experience with Rust.",
                "evidence": "Unrelated evidence.",
                "gold_status": "not_evidenced",
                "gold_quote": None,
                "category": "unrelated",
            },
        ],
    )

    corrections_path = root / "review_corrections.json"
    corrections_path.write_text(
        json.dumps(_corrections(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return corrections_path


@pytest.fixture()
def corpus(tmp_path: Path) -> tuple[Path, Path]:
    corrections_path = _build_fixture(tmp_path)
    return tmp_path, corrections_path


def _items(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def _by_id(path: Path) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in _items(path)}


def test_family_correction_applied(corpus: tuple[Path, Path]) -> None:
    data_dir, corrections_path = corpus
    summary = apply_corrections.run(corrections_path, data_dir=data_dir)

    assert summary["validation"] == "all_passed"
    labels = _by_id(data_dir / "corpus_sentence_labels.json")
    assert labels["jd-0014-23"]["family"] == "benefit"
    assert labels["jd-0014-23"]["importance"] == "required"
    assert _by_id(data_dir / "accepted_labels_eval_a.json")["jd-0002-33"]["family"] == "benefit"


def test_facing_correction_applied(corpus: tuple[Path, Path]) -> None:
    data_dir, corrections_path = corpus
    apply_corrections.run(corrections_path, data_dir=data_dir)

    item = _by_id(data_dir / "corpus_sentence_labels.json")["jd-0020-15"]
    assert item["candidate_facing"] is True
    assert item["family"] == "eligibility"
    assert item["confidence"] == 0.6


def test_span_removal(corpus: tuple[Path, Path]) -> None:
    data_dir, corrections_path = corpus
    apply_corrections.run(corrections_path, data_dir=data_dir)

    item = _by_id(data_dir / "corpus_sentence_labels.json")["jd-0048-14"]
    assert [span["text"] for span in item["concept_spans"]] == [
        "build the foundations for GitLab's agentic AI experiences"
    ]


def test_pair_quote_rules(corpus: tuple[Path, Path]) -> None:
    data_dir, corrections_path = corpus
    apply_corrections.run(corrections_path, data_dir=data_dir)

    pairs = _by_id(data_dir / "corpus_adjudication_pairs.json")
    agile = pairs["pair-S-1200"]
    assert agile["gold_status"] == "partial"
    assert agile["gold_quote"] == AGILE_QUOTE
    assert agile["gold_quote"] in agile["evidence"]

    datadog = pairs["pair-S-1592"]
    assert datadog["gold_status"] == "not_evidenced"
    assert datadog["gold_quote"] is None


def test_untouched_items_unchanged(corpus: tuple[Path, Path]) -> None:
    data_dir, corrections_path = corpus
    labels_path = data_dir / "corpus_sentence_labels.json"
    pairs_path = data_dir / "corpus_adjudication_pairs.json"

    before_label = json.dumps(
        _by_id(labels_path)["jd-7777-01"], ensure_ascii=False, separators=(",", ":")
    )
    before_pair = json.dumps(
        _by_id(pairs_path)["pair-X-0001"], ensure_ascii=False, separators=(",", ":")
    )

    apply_corrections.run(corrections_path, data_dir=data_dir)

    after_label = json.dumps(
        _by_id(labels_path)["jd-7777-01"], ensure_ascii=False, separators=(",", ":")
    )
    after_pair = json.dumps(
        _by_id(pairs_path)["pair-X-0001"], ensure_ascii=False, separators=(",", ":")
    )
    assert after_label == before_label
    assert after_pair == before_pair
    assert before_label.encode("utf-8") in labels_path.read_bytes()
    assert before_pair.encode("utf-8") in pairs_path.read_bytes()


def test_unknown_correction_id_fails(
    corpus: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir, corrections_path = corpus
    payload = copy.deepcopy(_corrections())
    payload["sentence_labels"].append({"id": "jd-missing-99", "family": "benefit"})
    bad_path = data_dir / "bad_corrections.json"
    bad_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    corpus_files = [
        path
        for path in data_dir.iterdir()
        if path.is_file() and path.name not in {"review_corrections.json", "bad_corrections.json"}
    ]
    before = {path.name: path.read_bytes() for path in corpus_files}

    monkeypatch.setattr(apply_corrections, "DATA_DIR", data_dir)
    exit_code = apply_corrections.main(["--corrections", str(bad_path)])

    assert exit_code == 1
    assert "jd-missing-99" in capsys.readouterr().err
    after = {path.name: path.read_bytes() for path in corpus_files}
    assert after == before
