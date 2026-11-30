"""Build the ESCO skill vocabulary and the scanner2 skill-sentence corpus.

The TechWolf sentence CSV (``sentence,skill``) is the baseline input: its
unique skill values become the production vocabulary and a capped sample of
its rows becomes the classifier-training corpus. An optional official ESCO
``skills_en.csv`` upgrades the vocabulary with concept URIs and alternative
labels; official entries win over TechWolf labels for the same concept.

These are generated artifacts. Do not edit ``data/esco_skills.json`` or
``data/scanner2_corpus/esco_skill_sentences.json`` by hand; rerun this CLI.

Usage, from ``api/``:

    python scripts/build_esco_vocab.py \
        --techwolf-csv data/scanner2_corpus/raw_techwolf_esco_sentences.csv

    python scripts/build_esco_vocab.py \
        --techwolf-csv data/scanner2_corpus/raw_techwolf_esco_sentences.csv \
        --official-csv data/official/skills_en.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

CORPUS_VERSION = "scanner2-corpus-v1"
CORPUS_KIND = "skill_sentences"
CORPUS_SOURCE = "techwolf-synthetic-esco-skill-sentences-v1.1.0"

DEFAULT_VOCAB_OUT = "data/esco_skills.json"
DEFAULT_CORPUS_OUT = "data/scanner2_corpus/esco_skill_sentences.json"
DEFAULT_MAX_SENTENCES_PER_SKILL = 3
DEFAULT_MAX_CORPUS_ITEMS = 40_000

# Keep "+", "#" and "." because they distinguish technical terms such as
# "C++", "C#" and "Node.js" that would otherwise collapse to the same slug.
_SLUG_SEPARATORS = re.compile(r"(?:[^\w+#.]|_)+", re.UNICODE)


def slugify(label: str) -> str:
    """Lowercase ``label`` and collapse other non-alphanumerics into single dashes."""

    return _SLUG_SEPARATORS.sub("-", label.casefold()).strip("-")


def sha256_file(path: str | Path) -> str:
    """Return the hex SHA-256 digest of a file."""

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_header(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _header_index(headers: Sequence[str], candidates: Iterable[str]) -> int | None:
    normalized = [_normalize_header(header) for header in headers]
    wanted = set(candidates)
    for index, header in enumerate(normalized):
        if header in wanted:
            return index
    return None


def _techwolf_rows(path: str | Path) -> tuple[list[tuple[str, str]], int]:
    """Read ``(sentence, skill)`` rows, skipping and counting malformed ones."""

    rows: list[tuple[str, str]] = []
    skipped = 0

    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        try:
            headers = next(reader)
        except StopIteration:
            return rows, skipped

        sentence_index = _header_index(headers, ("sentence", "sentences", "text"))
        skill_index = _header_index(headers, ("skill", "skills", "label"))
        if sentence_index is None or skill_index is None:
            raise ValueError(
                "TechWolf CSV must contain 'sentence' and 'skill' columns, "
                f"got {headers!r}",
            )

        required = max(sentence_index, skill_index)
        for row in reader:
            if len(row) <= required:
                skipped += 1
                continue
            sentence = row[sentence_index].strip()
            skill = row[skill_index].strip()
            if not sentence or not skill:
                skipped += 1
                continue
            rows.append((sentence, skill))

    return rows, skipped


def _is_uri_header(header: str) -> bool:
    return header == "concepturi" or header.endswith("concepturi") or header in {"uri", "skilluri"}


def _is_preferred_header(header: str) -> bool:
    return "preferredlabel" in header or header in {"preferredterm", "label"}


def _is_alt_header(header: str) -> bool:
    return "alternativelabel" in header or "altlabel" in header or header in {"aliases", "alias"}


def _official_entries(path: str | Path) -> tuple[list[dict[str, object]], int]:
    """Read an official ESCO skills CSV, skipping and counting malformed rows."""

    entries: list[dict[str, object]] = []
    skipped = 0
    seen_ids: set[str] = set()

    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []

        uri_header = next((header for header in headers if _is_uri_header(_normalize_header(header))), None)
        preferred_header = next(
            (header for header in headers if _is_preferred_header(_normalize_header(header))),
            None,
        )
        alt_header = next((header for header in headers if _is_alt_header(_normalize_header(header))), None)

        if uri_header is None or preferred_header is None:
            raise ValueError(
                "official ESCO CSV must contain conceptUri and preferredLabel columns, "
                f"got {headers!r}",
            )

        for row in reader:
            entry_id = (row.get(uri_header) or "").strip()
            label = (row.get(preferred_header) or "").strip()
            if not entry_id or not label:
                skipped += 1
                continue
            if entry_id in seen_ids:
                continue
            seen_ids.add(entry_id)

            raw_alt = (row.get(alt_header) or "") if alt_header is not None else ""
            alt_labels = [alias.strip() for alias in raw_alt.split("|") if alias.strip()]
            entries.append({"id": entry_id, "label": label, "alt_labels": alt_labels})

    entries.sort(key=lambda entry: str(entry["id"]))
    return entries, skipped


def _vocab_from_techwolf_rows(rows: Iterable[tuple[str, str]]) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    seen_labels: set[str] = set()
    seen_ids: set[str] = set()

    for _sentence, label in rows:
        if not label or label in seen_labels:
            continue
        seen_labels.add(label)

        slug = slugify(label)
        if not slug:
            continue
        entry_id = f"esco:{slug}"
        if entry_id in seen_ids:
            continue
        seen_ids.add(entry_id)
        entries.append({"id": entry_id, "label": label, "alt_labels": []})

    entries.sort(key=lambda entry: str(entry["id"]))
    return entries


def build_vocab_from_techwolf(path: str | Path) -> list[dict[str, object]]:
    """Build a vocabulary from the TechWolf ``sentence,skill`` CSV."""

    rows, _skipped = _techwolf_rows(path)
    return _vocab_from_techwolf_rows(rows)


def build_vocab_from_official(path: str | Path) -> list[dict[str, object]]:
    """Build a vocabulary from an official ESCO ``skills_en.csv`` export."""

    entries, _skipped = _official_entries(path)
    return entries


def merge_vocab(
    techwolf_entries: Sequence[dict[str, object]],
    official_entries: Sequence[dict[str, object]],
) -> list[dict[str, object]]:
    """Merge vocabularies, preferring official URIs/labels for the same concept."""

    official_ids = {str(entry["id"]) for entry in official_entries}
    official_slugs = {slugify(str(entry["label"])) for entry in official_entries}

    merged: list[dict[str, object]] = []
    seen_ids: set[str] = set()

    for entry in official_entries:
        entry_id = str(entry["id"])
        if entry_id in seen_ids:
            continue
        seen_ids.add(entry_id)
        merged.append(entry)

    for entry in techwolf_entries:
        entry_id = str(entry["id"])
        if entry_id in official_ids or slugify(str(entry["label"])) in official_slugs:
            continue
        if entry_id in seen_ids:
            continue
        seen_ids.add(entry_id)
        merged.append(entry)

    merged.sort(key=lambda entry: str(entry["id"]))
    return merged


def build_vocab(
    techwolf_path: str | Path | None = None,
    official_path: str | Path | None = None,
) -> list[dict[str, object]]:
    """Build the final vocabulary from either input, or both."""

    official = build_vocab_from_official(official_path) if official_path else []
    if techwolf_path is None:
        return official
    techwolf = build_vocab_from_techwolf(techwolf_path)
    if not official:
        return techwolf
    return merge_vocab(techwolf, official)


def _corpus_from_rows(
    rows: Iterable[tuple[str, str]],
    input_sha256: str,
    max_per_skill: int,
    max_items: int,
) -> dict[str, object]:
    if max_per_skill < 0 or max_items < 0:
        raise ValueError("max_per_skill and max_items must be non-negative")

    per_skill: dict[str, int] = {}
    items: list[dict[str, str]] = []

    for sentence, skill in rows:
        if len(items) >= max_items:
            break
        used = per_skill.get(skill, 0)
        if used >= max_per_skill:
            continue
        per_skill[skill] = used + 1
        items.append(
            {
                "id": f"esco-{len(items) + 1:04d}",
                "sentence": sentence,
                "skill": skill,
            },
        )

    return {
        "version": CORPUS_VERSION,
        "kind": CORPUS_KIND,
        "source": CORPUS_SOURCE,
        "count": len(items),
        "input_sha256": input_sha256,
        "items": items,
    }


def build_corpus(
    path: str | Path,
    max_per_skill: int = DEFAULT_MAX_SENTENCES_PER_SKILL,
    max_items: int = DEFAULT_MAX_CORPUS_ITEMS,
) -> dict[str, object]:
    """Build the classifier-training corpus envelope from the TechWolf CSV."""

    rows, _skipped = _techwolf_rows(path)
    return _corpus_from_rows(rows, sha256_file(path), max_per_skill, max_items)


def write_json(path: str | Path, payload: object) -> None:
    """Write compact, UTF-8 JSON and create parent directories."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build-esco-vocab",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--techwolf-csv", help="TechWolf sentence CSV with sentence,skill columns")
    parser.add_argument("--official-csv", help="official ESCO skills_en.csv export")
    parser.add_argument("--vocab-out", default=DEFAULT_VOCAB_OUT, help="vocabulary JSON output path")
    parser.add_argument("--corpus-out", default=DEFAULT_CORPUS_OUT, help="training corpus JSON output path")
    parser.add_argument(
        "--max-sentences-per-skill",
        type=int,
        default=DEFAULT_MAX_SENTENCES_PER_SKILL,
        help="maximum sentences kept per skill (default: 3)",
    )
    parser.add_argument(
        "--max-corpus-items",
        type=int,
        default=DEFAULT_MAX_CORPUS_ITEMS,
        help="maximum corpus items (default: 40000)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    if not args.techwolf_csv and not args.official_csv:
        parser.error("at least one of --techwolf-csv or --official-csv is required")

    skipped_rows = 0
    techwolf_rows: list[tuple[str, str]] | None = None
    official_entries: list[dict[str, object]] | None = None
    input_sha256: str | None = None

    if args.techwolf_csv:
        techwolf_rows, techwolf_skipped = _techwolf_rows(args.techwolf_csv)
        skipped_rows += techwolf_skipped
        input_sha256 = sha256_file(args.techwolf_csv)

    if args.official_csv:
        official_entries, official_skipped = _official_entries(args.official_csv)
        skipped_rows += official_skipped
        if input_sha256 is None:
            input_sha256 = sha256_file(args.official_csv)

    if techwolf_rows is not None:
        techwolf_vocab = _vocab_from_techwolf_rows(techwolf_rows)
        vocab = (
            merge_vocab(techwolf_vocab, official_entries)
            if official_entries is not None
            else techwolf_vocab
        )
    else:
        vocab = official_entries or []

    write_json(args.vocab_out, vocab)

    corpus_items = 0
    if techwolf_rows is not None and input_sha256 is not None:
        corpus = _corpus_from_rows(
            techwolf_rows,
            input_sha256,
            args.max_sentences_per_skill,
            args.max_corpus_items,
        )
        write_json(args.corpus_out, corpus)
        corpus_items = int(corpus["count"])

    summary = {
        "vocab_size": len(vocab),
        "corpus_items": corpus_items,
        "input_sha256": input_sha256,
        "skipped_rows": skipped_rows,
    }
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
