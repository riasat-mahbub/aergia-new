import json
from pathlib import Path

import pytest

from app.scanner.engine.adversarial import (
    TEMPLATE_CATEGORIES,
    build_pairs,
)

CORPUS_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "scanner2_corpus"
    / "adversarial_pairs.json"
)

QUOTE_STATUSES = {"supported", "partial", "conflicting"}
NULL_QUOTE_STATUSES = {"not_evidenced", "unverifiable"}
VALID_STATUSES = QUOTE_STATUSES | NULL_QUOTE_STATUSES


def test_pair_count_and_ids() -> None:
    items = build_pairs(100)

    assert len(items) == 100
    assert [item["id"] for item in items] == [
        f"adv-{index:04d}" for index in range(1, 101)
    ]


def test_deterministic() -> None:
    first = json.dumps(build_pairs(250))
    second = json.dumps(build_pairs(250))

    assert first == second


def test_gold_quote_substring_rule() -> None:
    for item in build_pairs(3000):
        status = item["gold_status"]
        quote = item["gold_quote"]
        evidence = item["evidence"]

        assert isinstance(evidence, str)
        if status in QUOTE_STATUSES:
            assert isinstance(quote, str)
            assert quote
            assert quote in evidence
        else:
            assert status in NULL_QUOTE_STATUSES
            assert quote is None


def test_category_balance() -> None:
    items = build_pairs(400)
    counts = {category: 0 for category in TEMPLATE_CATEGORIES}

    for item in items:
        counts[item["category"]] += 1

    assert all(count > 0 for count in counts.values())
    for count in counts.values():
        share = count / len(items)
        assert 0.10 <= share <= 0.20


def test_statuses_are_valid_enums() -> None:
    for item in build_pairs(400):
        assert item["gold_status"] in VALID_STATUSES


def test_corpus_file_matches_module() -> None:
    if not CORPUS_PATH.exists():
        pytest.skip(f"corpus file not generated: {CORPUS_PATH}")

    payload = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))

    assert payload["items"] == build_pairs(3000)
