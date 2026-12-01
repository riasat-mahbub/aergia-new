import importlib.util
import json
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


benefit_sweep = _load_script("select_benefit_sweep")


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
        ),
        encoding="utf-8",
    )


def _label(
    sentence_id: str,
    *,
    family: str = "other",
    candidate_facing: bool = False,
) -> dict[str, Any]:
    return {
        "id": sentence_id,
        "family": family,
        "candidate_facing": candidate_facing,
    }


def _sentence(sentence_id: str, text: str) -> dict[str, Any]:
    return {"id": sentence_id, "sentence": text}


def _fixture(tmp_path: Path) -> tuple[Path, Path]:
    corpus = tmp_path / "corpus.json"
    sentences = tmp_path / "sentences.json"
    _write_envelope(
        corpus,
        "sentence_labels",
        [
            _label("jd-0001-01", candidate_facing=True),
            _label("jd-0001-02", family="responsibility"),
        ],
    )
    _write_envelope(
        sentences,
        "jd_sentences",
        [
            _sentence("jd-0001-01", "We offer flexible hybrid work."),
            _sentence("jd-0001-02", "Build reliable backend services."),
        ],
    )
    return corpus, sentences


def _select(corpus_path: Path, sentences_path: Path):
    corpus = benefit_sweep.load_envelope(corpus_path)
    sentences = benefit_sweep.sentences_by_id(
        benefit_sweep.load_envelope(sentences_path)
    )
    return benefit_sweep.select_items(corpus["items"], sentences)


def test_selection_matches_indicators(tmp_path: Path) -> None:
    corpus_path, sentences_path = _fixture(tmp_path)

    items, missing = _select(corpus_path, sentences_path)

    assert missing == 0
    assert [item["id"] for item in items] == ["jd-0001-01"]
    assert items[0]["sentence"] == "We offer flexible hybrid work."


def test_selection_carries_current_labels(tmp_path: Path) -> None:
    corpus_path, sentences_path = _fixture(tmp_path)

    items, _missing = _select(corpus_path, sentences_path)

    assert items[0]["current_family"] == "other"
    assert items[0]["current_facing"] is True


def test_selection_deterministic(tmp_path: Path, capsys) -> None:
    corpus_path, sentences_path = _fixture(tmp_path)
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    args = [
        "--corpus",
        str(corpus_path),
        "--sentences",
        str(sentences_path),
    ]

    assert benefit_sweep.main([*args, "--out", str(first)]) == 0
    assert benefit_sweep.main([*args, "--out", str(second)]) == 0
    capsys.readouterr()

    assert first.read_bytes() == second.read_bytes()


def test_missing_sentence_skipped(tmp_path: Path, capsys) -> None:
    corpus_path = tmp_path / "corpus.json"
    sentences_path = tmp_path / "sentences.json"
    out_path = tmp_path / "out.json"
    _write_envelope(
        corpus_path,
        "sentence_labels",
        [
            _label("jd-0001-01", family="benefit", candidate_facing=True),
            _label("jd-0001-02"),
        ],
    )
    _write_envelope(
        sentences_path,
        "jd_sentences",
        [_sentence("jd-0001-02", "Eligible for tuition reimbursement.")],
    )

    assert (
        benefit_sweep.main(
            [
                "--corpus",
                str(corpus_path),
                "--sentences",
                str(sentences_path),
                "--out",
                str(out_path),
            ]
        )
        == 0
    )
    captured = capsys.readouterr()

    envelope = json.loads(out_path.read_text(encoding="utf-8"))
    assert [item["id"] for item in envelope["items"]] == ["jd-0001-02"]
    assert "skipped 1 corpus item" in captured.err
    assert json.loads(captured.out) == {
        "sweep_items": 1,
        "already_new_family": 0,
        "candidate_facing_in_sweep": 0,
    }
