import ast
import csv
import importlib.util
import json
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "build_esco_vocab.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("build_esco_vocab", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_esco_vocab = _load_script()


def _write_csv(path: Path, rows: list[list[str]]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return path


def test_techwolf_vocab_from_tmp_csv(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "techwolf.csv",
        [
            ["sentence", "skill"],
            ["The candidate uses Python, daily.", "python"],
            ["Prepared meals for guests.", "cooking"],
            ["Another Python sentence.", "python"],
            ["No skill here.", ""],
        ],
    )

    vocab = build_esco_vocab.build_vocab_from_techwolf(path)

    assert len(vocab) == 2
    ids = [entry["id"] for entry in vocab]
    assert ids == sorted(ids)
    assert all(entry_id.startswith("esco:") for entry_id in ids)
    assert {entry["label"] for entry in vocab} == {"python", "cooking"}
    assert all(entry["alt_labels"] == [] for entry in vocab)


def test_slug_keeps_tech_symbols(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "tech-symbols.csv",
        [
            ["sentence", "skill"],
            ["Uses C++ templates.", "C++"],
            ["Writes C# services.", "C#"],
            ["Builds Node.js APIs.", "Node.js"],
        ],
    )

    vocab = build_esco_vocab.build_vocab_from_techwolf(path)
    ids = [entry["id"] for entry in vocab]

    assert len(ids) == len(set(ids))
    assert "esco:c++" in ids
    assert "esco:c#" in ids
    assert any("node.js" in entry_id for entry_id in ids)


def test_official_vocab_parses_alt_labels(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "official.csv",
        [
            ["conceptUri", "preferredLabel", "alternativeLabels"],
            ["http://data.europa.eu/esco/skill/1", "Python", "python programming|py|"],
            ["http://data.europa.eu/esco/skill/2", "Cooking", "|cookery|"],
        ],
    )

    vocab = build_esco_vocab.build_vocab_from_official(path)

    assert [entry["id"] for entry in vocab] == [
        "http://data.europa.eu/esco/skill/1",
        "http://data.europa.eu/esco/skill/2",
    ]
    assert vocab[0]["alt_labels"] == ["python programming", "py"]
    assert vocab[1]["alt_labels"] == ["cookery"]


def test_corpus_selection_caps_per_skill(tmp_path: Path) -> None:
    rows = [["sentence", "skill"]]
    rows.extend([f"Python sentence {index}", "python"] for index in range(5))
    rows.extend([f"Cooking sentence {index}", "cooking"] for index in range(2))
    path = _write_csv(tmp_path / "sentences.csv", rows)

    capped = build_esco_vocab.build_corpus(path, max_per_skill=2, max_items=100)
    python_items = [item for item in capped["items"] if item["skill"] == "python"]

    assert len(python_items) == 2
    assert capped["count"] == 4

    limited = build_esco_vocab.build_corpus(path, max_per_skill=2, max_items=3)
    limited_python = [item for item in limited["items"] if item["skill"] == "python"]

    assert limited["count"] == 3
    assert len(limited["items"]) == 3
    assert len(limited_python) == 2


def test_corpus_envelope(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "sentences.csv",
        [
            ["sentence", "skill"],
            ["First sentence.", "python"],
            ["Second sentence.", "python"],
            ["Third sentence.", "cooking"],
        ],
    )

    corpus = build_esco_vocab.build_corpus(path, max_per_skill=3, max_items=10)

    assert corpus["version"] == "scanner2-corpus-v1"
    assert corpus["kind"] == "skill_sentences"
    assert corpus["source"] == "techwolf-synthetic-esco-skill-sentences-v1.1.0"
    assert len(corpus["input_sha256"]) == 64
    assert corpus["count"] == len(corpus["items"])
    assert [item["id"] for item in corpus["items"]] == [
        "esco-0001",
        "esco-0002",
        "esco-0003",
    ]


def test_merge_official_wins(tmp_path: Path) -> None:
    techwolf_path = _write_csv(
        tmp_path / "techwolf.csv",
        [
            ["sentence", "skill"],
            ["Uses Python.", "python"],
            ["Cooks meals.", "cooking"],
        ],
    )
    official_path = _write_csv(
        tmp_path / "official.csv",
        [
            ["conceptUri", "preferredLabel", "alternativeLabels"],
            ["http://data.europa.eu/esco/skill/1", "Python", "python programming|py"],
        ],
    )

    merged = build_esco_vocab.merge_vocab(
        build_esco_vocab.build_vocab_from_techwolf(techwolf_path),
        build_esco_vocab.build_vocab_from_official(official_path),
    )
    by_label = {entry["label"]: entry for entry in merged}

    assert len(merged) == 2
    assert by_label["Python"]["id"] == "http://data.europa.eu/esco/skill/1"
    assert by_label["Python"]["alt_labels"] == ["python programming", "py"]
    assert by_label["cooking"]["id"] == "esco:cooking"


def test_cli_writes_both_outputs(tmp_path: Path, capsys) -> None:
    techwolf_path = _write_csv(
        tmp_path / "techwolf.csv",
        [
            ["sentence", "skill"],
            ["Uses Python.", "python"],
            ["Cooks meals.", "cooking"],
            ["Missing skill.", ""],
        ],
    )
    vocab_out = tmp_path / "esco_skills.json"
    corpus_out = tmp_path / "corpus.json"

    exit_code = build_esco_vocab.main(
        [
            "--techwolf-csv",
            str(techwolf_path),
            "--vocab-out",
            str(vocab_out),
            "--corpus-out",
            str(corpus_out),
            "--max-sentences-per-skill",
            "1",
            "--max-corpus-items",
            "2",
        ],
    )

    assert exit_code == 0
    assert isinstance(json.loads(vocab_out.read_text(encoding="utf-8")), list)
    corpus = json.loads(corpus_out.read_text(encoding="utf-8"))
    assert corpus["count"] == 2

    summary = ast.literal_eval(capsys.readouterr().out.strip())
    assert summary["vocab_size"] == 2
    assert summary["corpus_items"] == 2
    assert summary["skipped_rows"] == 1
    assert len(summary["input_sha256"]) == 64
