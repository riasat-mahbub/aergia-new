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


classifier = _load_script("train_obligation_classifier")
nli = _load_script("train_nli_adjudicator")


def _write_envelope(path: Path, kind: str, items: list[dict[str, Any]]) -> Path:
    path.write_text(
        json.dumps({"version": "scanner2-corpus-v1", "kind": kind, "count": len(items), "items": items}),
        encoding="utf-8",
    )
    return path


def _word_offsets(text: str) -> list[tuple[int, int]]:
    offsets = []
    cursor = 0
    for word in text.split():
        start = text.find(word, cursor)
        cursor = start + len(word)
        offsets.append((start, cursor))
    return offsets


def _classifier_fixture(tmp_path: Path) -> dict[str, str]:
    sentence = "Experience with Docker required."
    labels = _write_envelope(
        tmp_path / "labels.json",
        "sentence_labels",
        [
            {
                "id": "jd-0001-01",
                "candidate_facing": True,
                "importance": "required",
                "family": "technical_skill",
                "concept_spans": [{"text": "Docker", "start": 900, "end": 906}],
            }
        ],
    )
    sentences = _write_envelope(
        tmp_path / "sentences.json",
        "jd_sentences",
        [
            {
                "id": "jd-0001-01",
                "jd_index": 1,
                "sentence": sentence,
                "start": 0,
                "end": len(sentence),
            }
        ],
    )
    texts = _write_envelope(tmp_path / "texts.json", "jd_texts", [{"jd_index": 1, "text": sentence}])
    esco = _write_envelope(
        tmp_path / "esco.json",
        "skill_sentences",
        [
            {"id": "esco-0001", "sentence": "We need Python scripting skills.", "skill": "python scripting"},
            {"id": "esco-0002", "sentence": "We need Python scripting skills.", "skill": "kubernetes"},
        ],
    )
    return {
        "labels": str(labels),
        "sentences": str(sentences),
        "texts": str(texts),
        "esco": str(esco),
    }


def _nli_fixture(tmp_path: Path) -> str:
    items = [
        {
            "id": f"pair-{index}",
            "hypothesis": "The candidate has Docker experience.",
            "evidence": f"Evidence sentence {index}",
            "gold_status": status,
            "gold_quote": None,
            "category": "synth",
        }
        for index, status in enumerate(nli.NLI_LABELS)
    ]
    return str(_write_envelope(tmp_path / "pairs.json", "adjudication_pairs_labeled", items))


def test_bio_tags_from_span() -> None:
    text = "We need Docker skills"
    offsets = _word_offsets(text)
    assert classifier.bio_tags_from_spans(offsets, [(8, 14)]) == [0, 0, 1, 0]
    assert classifier.bio_tags_from_spans(offsets, [(8, 21)]) == [0, 0, 1, 2]


def test_corpus_examples_resolve_sentence_text(tmp_path: Path) -> None:
    paths = _classifier_fixture(tmp_path)
    examples = classifier.build_corpus_examples(paths["labels"], paths["sentences"], paths["texts"])
    assert len(examples) == 1
    example = examples[0]
    assert example["id"] == "jd-0001-01"
    assert example["text"] == "Experience with Docker required."
    assert example["spans"] == [[16, 22]]
    assert example["facing"] == classifier.FACING_LABELS.index("true")
    assert example["importance"] == classifier.IMPORTANCE_LABELS.index("required")
    assert example["family"] == classifier.FAMILY_LABELS.index("technical_skill")


def test_esco_span_location(tmp_path: Path) -> None:
    assert classifier.locate_skill_span("We need Python scripting skills.", "python scripting") == (8, 24)
    assert classifier.locate_skill_span("We need Python scripting skills.", "kubernetes") is None

    paths = _classifier_fixture(tmp_path)
    examples = classifier.build_esco_examples(paths["esco"], max_items=10)
    assert [example["id"] for example in examples] == ["esco-0001"]
    assert examples[0]["spans"] == [[8, 24]]
    assert examples[0]["facing"] is None


def test_class_weights() -> None:
    weights = classifier.class_weights([0] * 10 + [1], num_classes=2)
    assert weights[1] > weights[0]
    assert abs(sum(weights) / len(weights) - 1.0) < 1e-9


def test_span_token_f1_sanity() -> None:
    features = [{"tags": [1, 2, 0, 0], "span_mask": [1, 1, 1, 1]}]
    assert classifier.span_token_f1(features, [{"tags": [1, 2, 0, 0]}]) == 1.0
    assert classifier.span_token_f1(features, [{"tags": [0, 0, 0, 0]}]) == 0.0
    # One gold span partially overlapping a predicted span: 1 tp, 1 fp, 1 fn.
    f1 = classifier.span_token_f1(features, [{"tags": [1, 1, 0, 0]}])
    assert 0.0 < f1 < 1.0
    assert f1 == 0.5


def test_nli_label_order() -> None:
    assert nli.NLI_LABELS == ["supported", "partial", "conflicting", "not_evidenced", "unverifiable"]
    assert nli.LABEL_TO_INDEX == {label: index for index, label in enumerate(nli.NLI_LABELS)}


def test_sanitize_tokenizer_config_drops_list_field(tmp_path: Path) -> None:
    for module in (classifier, nli):
        out = tmp_path / module.__name__
        out.mkdir()
        path = out / "tokenizer_config.json"
        path.write_text(
            json.dumps(
                {
                    "pad_token": "[PAD]",
                    "extra_special_tokens": ["[PAD]", "[CLS]", "[SEP]"],
                    "tokenizer_class": "DebertaV2Tokenizer",
                }
            ),
            encoding="utf-8",
        )
        module.sanitize_tokenizer_config(out)
        config = json.loads(path.read_text(encoding="utf-8"))
        assert "extra_special_tokens" not in config
        assert config["pad_token"] == "[PAD]"
        assert config["tokenizer_class"] == "DebertaV2Tokenizer"


def test_dry_run_classifier(tmp_path: Path) -> None:
    paths = _classifier_fixture(tmp_path)
    out = tmp_path / "classifier"
    code = classifier.main(
        [
            "--dry-run",
            "--out",
            str(out),
            "--corpus",
            paths["labels"],
            "--esco",
            paths["esco"],
            "--sentences-train",
            paths["sentences"],
            "--texts-train",
            paths["texts"],
        ]
    )
    assert code == 0
    metadata = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["base_model"] == classifier.BASE_MODEL
    assert metadata["base_revision"] == classifier.BASE_REVISION
    assert metadata["labels"]["span"] == ["O", "B", "I"]
    assert metadata["val_metrics"]["dry_run"] is True
    assert (out / "heads.pt").is_file()


def test_dry_run_nli(tmp_path: Path) -> None:
    corpus = _nli_fixture(tmp_path)
    out = tmp_path / "nli"
    code = nli.main(["--dry-run", "--out", str(out), "--corpus", corpus])
    assert code == 0
    metadata = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["base_model"] == nli.BASE_MODEL
    assert metadata["base_revision"] == nli.BASE_REVISION
    assert metadata["labels"] == nli.NLI_LABELS
    assert metadata["base_head"] == "replaced-3way-nli"
    assert metadata["val_metrics"]["dry_run"] is True
    assert (out / "heads.pt").is_file()
