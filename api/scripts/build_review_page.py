"""Build a self-contained HTML review page for the Scanner2 corpus.

The page samples sentence labels, adjudication pairs, and held-out eval labels
with a deterministic seed, then renders them for manual review.  All content is
escaped and the resulting file needs no network access, frameworks, or assets.

Usage, from ``api/``:

    python scripts/build_review_page.py
"""

from __future__ import annotations

import argparse
import html
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

CORPUS_DIR = Path("data/scanner2_corpus")
DEFAULT_OUT = CORPUS_DIR / "review.html"

LABELS_PATH = CORPUS_DIR / "corpus_sentence_labels.json"
SENTENCES_PATH = CORPUS_DIR / "jd_sentences_train.json"
TEXTS_PATH = CORPUS_DIR / "jd_texts_train.json"
PAIRS_PATH = CORPUS_DIR / "corpus_adjudication_pairs.json"

EVAL_LABEL_PATHS = (
    CORPUS_DIR / "accepted_labels_eval_a.json",
    CORPUS_DIR / "accepted_labels_eval_b.json",
)
EVAL_SENTENCES_PATH = CORPUS_DIR / "jd_sentences_eval.json"
EVAL_TEXTS_PATH = CORPUS_DIR / "jd_texts_eval.json"

CONTEXT_CHARS = 80

STATUS_CLASSES = {
    "supported": "status-supported",
    "partial": "status-partial",
    "conflicting": "status-conflicting",
    "not_evidenced": "status-not-evidenced",
    "unverifiable": "status-unverifiable",
}

SECTION_NAMES = {
    "sentence": "sentence_labels",
    "adjudication": "adjudication_pairs",
    "eval": "eval_labels",
}


def load_items(path: str | Path) -> list[dict[str, Any]]:
    """Read a corpus envelope and return its ``items`` list."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return payload["items"]
    if isinstance(payload, list):
        return payload
    raise ValueError(f"{path}: expected an object with an items list")


def _sorted(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda item: str(item.get("id", "")))


def _index_by_id(items: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in items if "id" in item}


def _index_texts(items: Sequence[dict[str, Any]]) -> dict[Any, str]:
    texts: dict[Any, str] = {}
    for item in items:
        index = item.get("jd_index")
        text = item.get("text")
        if index is None or text is None:
            continue
        texts[index] = text
        try:
            texts[int(index)] = text
        except (TypeError, ValueError):
            pass
    return texts


def sample_sentence_labels(
    items: Sequence[dict[str, Any]], count: int, rng: random.Random
) -> list[dict[str, Any]]:
    """Stratified sentence-label sample: 60% candidate-facing, 40% not."""

    count = max(0, min(count, len(items)))
    if count == 0:
        return []

    true_count = round(count * 0.6)
    false_count = count - true_count

    all_true = _sorted([item for item in items if item.get("candidate_facing")])
    all_false = _sorted([item for item in items if not item.get("candidate_facing")])

    preferred_true = [item for item in all_true if item.get("concept_spans")]
    true_pool = preferred_true if len(preferred_true) >= true_count else all_true

    chosen_true = rng.sample(true_pool, min(true_count, len(true_pool)))
    chosen_false = rng.sample(all_false, min(false_count, len(all_false)))
    chosen = chosen_true + chosen_false

    if len(chosen) < count:
        chosen_ids = {str(item["id"]) for item in chosen}
        remainder = [item for item in _sorted(items) if str(item["id"]) not in chosen_ids]
        chosen.extend(remainder[: count - len(chosen)])

    return _sorted(chosen)


def sample_adjudication_pairs(
    items: Sequence[dict[str, Any]], count: int, rng: random.Random
) -> dict[str, list[dict[str, Any]]]:
    """Sample balanced real / synth / adversarial pair strata."""

    count = max(0, min(count, len(items)))
    real_count = count // 3
    synth_count = count // 3
    adversarial_count = count - real_count - synth_count

    strata = {
        "real": _sorted([item for item in items if item.get("category") == "real"]),
        "synth": _sorted([item for item in items if item.get("category") == "synth"]),
        "adversarial": _sorted(
            [item for item in items if item.get("category") not in {"real", "synth"}]
        ),
    }
    targets = {
        "real": real_count,
        "synth": synth_count,
        "adversarial": adversarial_count,
    }

    sampled: dict[str, list[dict[str, Any]]] = {}
    for name, pool in strata.items():
        sampled[name] = _sorted(rng.sample(pool, min(targets[name], len(pool))))

    # If a stratum is too small, backfill from the other strata to reach count.
    total = sum(len(value) for value in sampled.values())
    if total < count:
        chosen_ids = {str(item["id"]) for values in sampled.values() for item in values}
        remainder = [
            item
            for name in ("adversarial", "real", "synth")
            for item in strata[name]
            if str(item["id"]) not in chosen_ids
        ]
        for item in remainder[: count - total]:
            category = item.get("category")
            name = category if category in {"real", "synth"} else "adversarial"
            sampled[name].append(item)
            sampled[name] = _sorted(sampled[name])

    return sampled


def sample_eval_labels(
    items: Sequence[dict[str, Any]], count: int, rng: random.Random
) -> list[dict[str, Any]]:
    """Sample held-out eval labels uniformly from the combined a/b set."""

    count = max(0, min(count, len(items)))
    if count == 0:
        return []
    return _sorted(rng.sample(_sorted(items), count))


def _clamp(start: int, end: int, low: int, high: int) -> tuple[int, int]:
    return max(low, min(start, high)), max(low, min(end, high))


def render_annotated(
    text: str,
    sentence_start: int,
    sentence_end: int,
    concept_spans: Sequence[dict[str, Any]],
    constraint_spans: Sequence[dict[str, Any]],
) -> str:
    """Render a JD context slice with the sentence and spans marked up."""

    low = max(0, sentence_start - CONTEXT_CHARS)
    high = min(len(text), sentence_end + CONTEXT_CHARS)
    if low >= high:
        return html.escape(text)

    spans: list[tuple[int, int, str]] = []
    for span in concept_spans:
        start, end = _clamp(int(span["start"]), int(span["end"]), low, high)
        if start < end:
            spans.append((start, end, "concept"))
    for span in constraint_spans:
        start, end = _clamp(int(span["start"]), int(span["end"]), low, high)
        if start < end:
            spans.append((start, end, "constraint"))
    sent_start, sent_end = _clamp(sentence_start, sentence_end, low, high)
    if sent_start < sent_end:
        spans.append((sent_start, sent_end, "sentence"))

    points = {low, high}
    for start, end, _ in spans:
        points.add(start)
        points.add(end)

    parts: list[str] = []
    ordered = sorted(points)
    for start, end in zip(ordered, ordered[1:]):
        if start >= end:
            continue
        kinds = {kind for span_start, span_end, kind in spans if span_start <= start and span_end >= end}
        opens: list[str] = []
        closes: list[str] = []
        if "sentence" in kinds:
            opens.append('<strong class="sentence">')
            closes.insert(0, "</strong>")
        if "constraint" in kinds:
            opens.append('<span class="constraint">')
            closes.insert(0, "</span>")
        if "concept" in kinds:
            opens.append('<mark class="concept">')
            closes.insert(0, "</mark>")
        parts.append("".join(opens) + html.escape(text[start:end]) + "".join(closes))

    return "".join(parts)


def render_quote(evidence: str, quote: str | None) -> str:
    """Escape evidence and wrap the gold quote in a highlight when found."""

    if not quote:
        return html.escape(evidence)
    index = evidence.find(quote)
    if index < 0:
        index = evidence.lower().find(quote.lower())
    if index < 0:
        return html.escape(evidence)
    end = index + len(quote)
    return (
        html.escape(evidence[:index])
        + '<mark class="gold-quote">'
        + html.escape(evidence[index:end])
        + "</mark>"
        + html.escape(evidence[end:])
    )


def _badge(text: Any, css_class: str = "") -> str:
    classes = "badge" + (f" {css_class}" if css_class else "")
    return f'<span class="{classes}">{html.escape(str(text))}</span>'


def _decision_html() -> str:
    return (
        '<div class="decisions" role="group" aria-label="Review decision">'
        '<button type="button" class="decision" data-decision="agree" aria-pressed="false">Agree</button>'
        '<button type="button" class="decision" data-decision="disagree" aria-pressed="false">Disagree</button>'
        '<button type="button" class="decision" data-decision="unsure" aria-pressed="false">Unsure</button>'
        "</div>"
        '<label class="note-wrap" hidden>Disagree note'
        '<input type="text" class="note" placeholder="Optional note explaining the disagreement">'
        "</label>"
    )


def _confidence(value: Any) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return str(value)


def _sentence_card(
    index: int,
    entry: dict[str, Any],
    section: str,
    *,
    is_eval: bool = False,
) -> str:
    item = entry["item"]
    sentence = entry.get("sentence")
    text = entry.get("text")

    badges = []
    badges.append(
        _badge(
            "candidate-facing" if item.get("candidate_facing") else "not candidate-facing",
            "candidate-facing" if item.get("candidate_facing") else "candidate-not-facing",
        )
    )
    badges.append(_badge(f"importance: {item.get('importance', 'unknown')}"))
    badges.append(_badge(f"family: {item.get('family', 'other')}"))
    relation = item.get("relation_hint")
    badges.append(_badge(f"relation: {relation if relation else 'none'}"))
    badges.append(_badge(f"confidence: {_confidence(item.get('confidence', 'n/a'))}"))
    if is_eval:
        badges.append(_badge("eval", "eval-tag"))

    if text is not None and sentence is not None:
        body = render_annotated(
            text,
            int(sentence["start"]),
            int(sentence["end"]),
            item.get("concept_spans") or [],
            item.get("constraint_spans") or [],
        )
    elif sentence is not None:
        body = f'<strong class="sentence">{html.escape(str(sentence.get("sentence", "")))}</strong>'
    else:
        body = '<em class="missing">Sentence lookup unavailable.</em>'

    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        f'data-section="{SECTION_NAMES[section]}">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<div class="jd-context">{body}</div>'
        f"{_decision_html()}"
        "</article>"
    )


def _pair_card(index: int, item: dict[str, Any]) -> str:
    status = str(item.get("gold_status", "unverifiable"))
    status_class = STATUS_CLASSES.get(status, "status-unverifiable")
    badges = [
        _badge(f"category: {item.get('category', 'unknown')}", "category"),
        _badge(f"gold: {status}", status_class),
    ]
    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        f'data-section="{SECTION_NAMES["adjudication"]}">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<p class="hypothesis"><span class="label">Hypothesis:</span> '
        f'{html.escape(str(item.get("hypothesis", "")))}</p>'
        '<blockquote class="evidence"><span class="label">Evidence:</span> '
        f'{render_quote(str(item.get("evidence", "")), item.get("gold_quote"))}</blockquote>'
        f"{_decision_html()}"
        "</article>"
    )


def _resolve_entries(
    labels: Sequence[dict[str, Any]],
    sentences: dict[str, dict[str, Any]],
    texts: dict[Any, str],
) -> list[dict[str, Any]]:
    entries = []
    for item in labels:
        sentence = sentences.get(str(item.get("id")))
        text = None
        if sentence is not None and "jd_index" in sentence:
            text = texts.get(sentence["jd_index"])
            if text is None:
                try:
                    text = texts.get(int(sentence["jd_index"]))
                except (TypeError, ValueError):
                    pass
        entries.append({"item": item, "sentence": sentence, "text": text})
    return entries


def build_review(
    *,
    labels_path: str | Path = LABELS_PATH,
    sentences_path: str | Path = SENTENCES_PATH,
    texts_path: str | Path = TEXTS_PATH,
    pairs_path: str | Path = PAIRS_PATH,
    eval_labels_paths: Sequence[str | Path] = EVAL_LABEL_PATHS,
    eval_sentences_path: str | Path = EVAL_SENTENCES_PATH,
    eval_texts_path: str | Path = EVAL_TEXTS_PATH,
    seed: int = 7,
    sentence_count: int = 50,
    pair_count: int = 30,
    eval_count: int = 10,
) -> str:
    """Sample the corpora and return the complete review page HTML."""

    rng = random.Random(seed)

    labels = sample_sentence_labels(load_items(labels_path), sentence_count, rng)
    pairs = sample_adjudication_pairs(load_items(pairs_path), pair_count, rng)

    eval_items = [
        item for path in eval_labels_paths for item in load_items(path)
    ]
    eval_labels = sample_eval_labels(eval_items, eval_count, rng)

    sentence_entries = _resolve_entries(
        labels,
        _index_by_id(load_items(sentences_path)),
        _index_texts(load_items(texts_path)),
    )
    eval_entries = _resolve_entries(
        eval_labels,
        _index_by_id(load_items(eval_sentences_path)),
        _index_texts(load_items(eval_texts_path)),
    )

    pair_count_total = sum(len(values) for values in pairs.values())
    total = len(sentence_entries) + pair_count_total + len(eval_entries)

    sentence_cards = "".join(
        _sentence_card(index, entry, "sentence")
        for index, entry in enumerate(sentence_entries, start=1)
    )
    pair_cards = "".join(
        _pair_card(index, item)
        for index, item in enumerate(
            pairs["real"] + pairs["synth"] + pairs["adversarial"], start=1
        )
    )
    eval_cards = "".join(
        _sentence_card(index, entry, "eval", is_eval=True)
        for index, entry in enumerate(eval_entries, start=1)
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scanner2 corpus review</title>
<style>
:root {{
  --bg: #f3f4f6;
  --card: #ffffff;
  --border: #e5e7eb;
  --muted: #6b7280;
  --text: #111827;
  --accent: #2563eb;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}}
header.sticky {{
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(255, 255, 255, 0.97);
  border-bottom: 1px solid var(--border);
  padding: 12px 24px 10px;
  backdrop-filter: blur(6px);
}}
.header-inner {{
  max-width: 980px;
  margin: 0 auto;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
}}
h1 {{ margin: 0; font-size: 20px; line-height: 1.25; }}
.subtitle {{ margin: 3px 0 0; color: var(--muted); font-size: 13px; }}
.instructions {{
  max-width: 980px;
  margin: 7px auto 0;
  color: #4b5563;
  font-size: 13px;
}}
main {{ max-width: 980px; margin: 0 auto; padding: 24px 20px 64px; }}
section {{ margin-bottom: 44px; }}
h2 {{ font-size: 18px; margin: 0 0 4px; }}
.section-note {{ margin: 0 0 12px; color: var(--muted); font-size: 13px; }}
.card {{
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 15px 17px 14px;
  margin: 13px 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}}
.card-head {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 9px; }}
.index {{ font-weight: 700; color: var(--muted); font-variant-numeric: tabular-nums; }}
.badges {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.badge {{
  display: inline-block;
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 8px;
  border-radius: 999px;
  background: #f3f4f6;
  border: 1px solid #e5e7eb;
  color: #374151;
}}
.badge.eval-tag {{ background: #ede9fe; border-color: #c4b5fd; color: #5b21b6; }}
.badge.candidate-facing {{ background: #ecfdf5; border-color: #a7f3d0; color: #065f46; }}
.badge.candidate-not-facing {{ background: #f9fafb; color: #6b7280; }}
.status-supported {{ background: #dcfce7; border-color: #86efac; color: #166534; }}
.status-partial {{ background: #fef3c7; border-color: #fcd34d; color: #92400e; }}
.status-conflicting {{ background: #fee2e2; border-color: #fca5a5; color: #991b1b; }}
.status-not-evidenced {{ background: #f3f4f6; border-color: #d1d5db; color: #4b5563; }}
.status-unverifiable {{ background: #dbeafe; border-color: #93c5fd; color: #1e40af; }}
.jd-context {{
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #fafafa;
  border: 1px solid #f0f0f0;
  border-radius: 6px;
  padding: 9px 11px;
  font-size: 14px;
}}
strong.sentence {{ font-weight: 650; background: #fff7ed; }}
mark.concept {{ background: #fef08a; color: inherit; padding: 0 1px; border-radius: 2px; }}
span.constraint {{
  background: #dbeafe;
  border-bottom: 2px solid #60a5fa;
  padding: 0 1px;
  border-radius: 2px;
}}
mark.gold-quote {{ background: #bbf7d0; color: inherit; padding: 0 2px; border-radius: 2px; }}
.hypothesis {{ margin: 8px 0; font-size: 14px; }}
.evidence {{
  margin: 8px 0;
  padding: 9px 11px;
  background: #fafafa;
  border-left: 3px solid #d1d5db;
  border-radius: 4px;
  font-size: 14px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.label {{ font-weight: 650; color: #374151; }}
.decisions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }}
.decision {{
  appearance: none;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #374151;
  border-radius: 7px;
  padding: 6px 14px;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}}
.decision:hover {{ border-color: #9ca3af; background: #f9fafb; }}
.decision.selected[data-decision="agree"] {{ background: #16a34a; border-color: #16a34a; color: #fff; }}
.decision.selected[data-decision="disagree"] {{ background: #dc2626; border-color: #dc2626; color: #fff; }}
.decision.selected[data-decision="unsure"] {{ background: #d97706; border-color: #d97706; color: #fff; }}
.note-wrap {{ display: block; margin-top: 10px; font-size: 13px; color: #4b5563; }}
.note-wrap[hidden] {{ display: none; }}
.note {{
  display: block;
  width: 100%;
  margin-top: 4px;
  padding: 7px 9px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  font: inherit;
  font-size: 13px;
}}
.export-btn {{
  appearance: none;
  border: 1px solid #1d4ed8;
  background: var(--accent);
  color: #fff;
  border-radius: 8px;
  padding: 9px 15px;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}}
.export-btn:hover {{ background: #1d4ed8; }}
.bottom-export {{ text-align: center; margin-top: 10px; }}
.missing {{ color: #b91c1c; }}
</style>
</head>
<body>
<header class="sticky">
  <div class="header-inner">
    <div>
      <h1>Scanner2 corpus review</h1>
      <p class="subtitle">{total} items &middot; {len(sentence_entries)} sentence labels, {pair_count_total} adjudication pairs, {len(eval_entries)} eval labels &middot; seed {seed}</p>
    </div>
    <button type="button" class="export-btn" id="export-top">Export decisions</button>
  </div>
  <p class="instructions">For each item choose <strong>Agree</strong>, <strong>Disagree</strong>, or <strong>Unsure</strong>. Disagree accepts an optional note. Unanswered items export as &ldquo;skipped&rdquo;. Nothing leaves this page.</p>
</header>
<main>
<section id="sentence-labels">
  <h2>Sentence labels (train)</h2>
  <p class="section-note">Yellow marks are concept spans; blue-underlined text is constraint spans. The target sentence is shaded.</p>
  {sentence_cards}
</section>
<section id="adjudication-pairs">
  <h2>Adjudication pairs</h2>
  <p class="section-note">Green highlight marks the gold quote inside the evidence when one is present.</p>
  {pair_cards}
</section>
<section id="eval-labels">
  <h2>Held-out eval labels</h2>
  <p class="section-note">Same rendering as the training labels, resolved against the eval JD texts.</p>
  {eval_cards}
</section>
<div class="bottom-export">
  <button type="button" class="export-btn" id="export-bottom">Export decisions</button>
</div>
</main>
<script>
window.REVIEW_SEED = {int(seed)};
(function () {{
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card[data-item-id]'));
  cards.forEach(function (card) {{
    var buttons = Array.prototype.slice.call(card.querySelectorAll('.decision'));
    var noteWrap = card.querySelector('.note-wrap');
    buttons.forEach(function (button) {{
      button.addEventListener('click', function () {{
        var decision = button.getAttribute('data-decision');
        card.setAttribute('data-decision', decision);
        buttons.forEach(function (other) {{
          var selected = other === button;
          other.classList.toggle('selected', selected);
          other.setAttribute('aria-pressed', selected ? 'true' : 'false');
        }});
        if (noteWrap) noteWrap.hidden = decision !== 'disagree';
      }});
    }});
  }});
  function exportDecisions() {{
    var decisions = cards.map(function (card) {{
      var decision = card.getAttribute('data-decision') || 'skipped';
      var noteInput = card.querySelector('.note');
      var note = null;
      if (decision === 'disagree' && noteInput && noteInput.value.trim()) {{
        note = noteInput.value.trim();
      }}
      return {{
        item_id: card.getAttribute('data-item-id'),
        section: card.getAttribute('data-section'),
        decision: decision,
        note: note
      }};
    }});
    var payload = JSON.stringify({{ seed: window.REVIEW_SEED, decisions: decisions }}, null, 2);
    var blob = new Blob([payload], {{ type: 'application/json' }});
    var url = URL.createObjectURL(blob);
    var link = document.createElement('a');
    link.href = url;
    link.download = 'scanner2_review_decisions.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () {{ URL.revokeObjectURL(url); }}, 0);
  }}
  Array.prototype.slice.call(document.querySelectorAll('.export-btn')).forEach(function (button) {{
    button.addEventListener('click', exportDecisions);
  }});
}})();
</script>
</body>
</html>
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build-review-page",
        description="Build a self-contained HTML review page for Scanner2 corpus samples.",
    )
    parser.add_argument("--seed", type=int, default=7, help="deterministic sampling seed")
    parser.add_argument("--sentence-count", type=int, default=50, help="sentence labels to sample")
    parser.add_argument("--pair-count", type=int, default=30, help="adjudication pairs to sample")
    parser.add_argument("--eval-count", type=int, default=10, help="held-out eval labels to sample")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output HTML path")
    args = parser.parse_args(argv)

    page = build_review(
        seed=args.seed,
        sentence_count=args.sentence_count,
        pair_count=args.pair_count,
        eval_count=args.eval_count,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
