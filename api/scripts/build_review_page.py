"""Build a self-contained HTML review page for the Scanner2 corpus.

In the default ``sample`` mode the page samples sentence labels, adjudication
pairs, and held-out eval labels with a deterministic seed, then renders them for
manual review.  The ``corrections`` mode instead shows exactly what the
review-driven fix pass changed: the direct review corrections and a stratified
sample of the benefit sweep relabels.  All content is escaped and the resulting
file needs no network access, frameworks, or assets.

Usage, from ``api/``:

    python scripts/build_review_page.py
    python scripts/build_review_page.py --mode corrections \\
        --out data/scanner2_corpus/review_corrections.html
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
DEFAULT_CORRECTIONS_OUT = CORPUS_DIR / "review_corrections.html"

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

CORRECTIONS_PATH = CORPUS_DIR / "review_corrections.json"
SWEEP_LABELS_PATH = CORPUS_DIR / "benefit_sweep_labels.json"
SWEEP_TASKS_PATH = CORPUS_DIR / "benefit_sweep_tasks.json"

CONTEXT_CHARS = 80

DEFAULT_EXPORT = "scanner2_review_decisions.json"
CORRECTIONS_EXPORT = "scanner2_corrections_review.json"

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

#: Deterministic strata for the corrections-mode sweep sample.
SWEEP_STRATA = (
    ("benefit", 7),
    ("company_info", 2),
    ("process", 1),
    ("candidate_facing", 2),
)

#: Genuinely ambiguous sweep ids that must appear in their matching stratum.
SWEEP_FORCE_IDS = frozenset({"jd-0007-25", "jd-0015-56", "jd-0038-52"})

_STYLE = """:root {
  --bg: #f3f4f6;
  --card: #ffffff;
  --border: #e5e7eb;
  --muted: #6b7280;
  --text: #111827;
  --accent: #2563eb;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
header.sticky {
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(255, 255, 255, 0.97);
  border-bottom: 1px solid var(--border);
  padding: 12px 24px 10px;
  backdrop-filter: blur(6px);
}
.header-inner {
  max-width: 980px;
  margin: 0 auto;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
}
h1 { margin: 0; font-size: 20px; line-height: 1.25; }
.subtitle { margin: 3px 0 0; color: var(--muted); font-size: 13px; }
.instructions {
  max-width: 980px;
  margin: 7px auto 0;
  color: #4b5563;
  font-size: 13px;
}
main { max-width: 980px; margin: 0 auto; padding: 24px 20px 64px; }
section { margin-bottom: 44px; }
h2 { font-size: 18px; margin: 0 0 4px; }
.section-note { margin: 0 0 12px; color: var(--muted); font-size: 13px; }
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 15px 17px 14px;
  margin: 13px 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.card-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 9px; }
.index { font-weight: 700; color: var(--muted); font-variant-numeric: tabular-nums; }
.badges { display: flex; flex-wrap: wrap; gap: 6px; }
.badge {
  display: inline-block;
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 8px;
  border-radius: 999px;
  background: #f3f4f6;
  border: 1px solid #e5e7eb;
  color: #374151;
}
.badge.eval-tag { background: #ede9fe; border-color: #c4b5fd; color: #5b21b6; }
.badge.candidate-facing { background: #ecfdf5; border-color: #a7f3d0; color: #065f46; }
.badge.candidate-not-facing { background: #f9fafb; color: #6b7280; }
.status-supported { background: #dcfce7; border-color: #86efac; color: #166534; }
.status-partial { background: #fef3c7; border-color: #fcd34d; color: #92400e; }
.status-conflicting { background: #fee2e2; border-color: #fca5a5; color: #991b1b; }
.status-not-evidenced { background: #f3f4f6; border-color: #d1d5db; color: #4b5563; }
.status-unverifiable { background: #dbeafe; border-color: #93c5fd; color: #1e40af; }
.jd-context {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #fafafa;
  border: 1px solid #f0f0f0;
  border-radius: 6px;
  padding: 9px 11px;
  font-size: 14px;
}
strong.sentence { font-weight: 650; background: #fff7ed; }
mark.concept { background: #fef08a; color: inherit; padding: 0 1px; border-radius: 2px; }
span.constraint {
  background: #dbeafe;
  border-bottom: 2px solid #60a5fa;
  padding: 0 1px;
  border-radius: 2px;
}
mark.gold-quote { background: #bbf7d0; color: inherit; padding: 0 2px; border-radius: 2px; }
.hypothesis { margin: 8px 0; font-size: 14px; }
.evidence {
  margin: 8px 0;
  padding: 9px 11px;
  background: #fafafa;
  border-left: 3px solid #d1d5db;
  border-radius: 4px;
  font-size: 14px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.label { font-weight: 650; color: #374151; }
.decisions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.decision {
  appearance: none;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #374151;
  border-radius: 7px;
  padding: 6px 14px;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.decision:hover { border-color: #9ca3af; background: #f9fafb; }
.decision.selected[data-decision="agree"] { background: #16a34a; border-color: #16a34a; color: #fff; }
.decision.selected[data-decision="disagree"] { background: #dc2626; border-color: #dc2626; color: #fff; }
.decision.selected[data-decision="unsure"] { background: #d97706; border-color: #d97706; color: #fff; }
.note-wrap { display: block; margin-top: 10px; font-size: 13px; color: #4b5563; }
.note-wrap[hidden] { display: none; }
.note {
  display: block;
  width: 100%;
  margin-top: 4px;
  padding: 7px 9px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  font: inherit;
  font-size: 13px;
}
.export-btn {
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
}
.export-btn:hover { background: #1d4ed8; }
.bottom-export { text-align: center; margin-top: 10px; }
.missing { color: #b91c1c; }"""

_CORRECTIONS_EXTRA_STYLE = """
.framing {
  margin: 8px 0;
  padding: 8px 11px;
  background: #eff6ff;
  border-left: 3px solid #60a5fa;
  border-radius: 4px;
  font-size: 14px;
  font-weight: 550;
}"""

_SCRIPT_TEMPLATE = """<script>
window.REVIEW_SEED = __SEED__;
(function () {
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card[data-item-id]'));
  cards.forEach(function (card) {
    var buttons = Array.prototype.slice.call(card.querySelectorAll('.decision'));
    var noteWrap = card.querySelector('.note-wrap');
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        var decision = button.getAttribute('data-decision');
        card.setAttribute('data-decision', decision);
        buttons.forEach(function (other) {
          var selected = other === button;
          other.classList.toggle('selected', selected);
          other.setAttribute('aria-pressed', selected ? 'true' : 'false');
        });
        if (noteWrap) noteWrap.hidden = decision !== 'disagree';
      });
    });
  });
  function exportDecisions() {
    var decisions = cards.map(function (card) {
      var decision = card.getAttribute('data-decision') || 'skipped';
      var noteInput = card.querySelector('.note');
      var note = null;
      if (decision === 'disagree' && noteInput && noteInput.value.trim()) {
        note = noteInput.value.trim();
      }
      return {
        item_id: card.getAttribute('data-item-id'),
        section: card.getAttribute('data-section'),
        decision: decision,
        note: note
      };
    });
    var payload = JSON.stringify({ seed: window.REVIEW_SEED, decisions: decisions }, null, 2);
    var blob = new Blob([payload], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var link = document.createElement('a');
    link.href = url;
    link.download = '__EXPORT__';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  }
  Array.prototype.slice.call(document.querySelectorAll('.export-btn')).forEach(function (button) {
    button.addEventListener('click', exportDecisions);
  });
})();
</script>"""

_PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
__STYLE____EXTRA_STYLE__
</style>
</head>
<body>
<header class="sticky">
  <div class="header-inner">
    <div>
      <h1>__TITLE__</h1>
      <p class="subtitle">__SUBTITLE__</p>
    </div>
    <button type="button" class="export-btn" id="export-top">Export decisions</button>
  </div>
  <p class="instructions">__INSTRUCTIONS__</p>
</header>
<main>
__SECTIONS__
<div class="bottom-export">
  <button type="button" class="export-btn" id="export-bottom">Export decisions</button>
</div>
</main>
__SCRIPT__
</body>
</html>
"""


def _page_script(seed: int, export_filename: str = DEFAULT_EXPORT) -> str:
    """Return the shared decision/export script for a review page."""

    return _SCRIPT_TEMPLATE.replace("__SEED__", str(int(seed))).replace(
        "__EXPORT__", export_filename
    )


def _section_html(section_id: str, heading: str, note: str, cards: str) -> str:
    return (
        f'<section id="{section_id}">\n'
        f"  <h2>{heading}</h2>\n"
        f'  <p class="section-note">{note}</p>\n'
        f"  {cards}\n"
        "</section>"
    )


def _render_page(
    *,
    title: str,
    subtitle: str,
    instructions: str,
    sections: str,
    seed: int,
    export_filename: str = DEFAULT_EXPORT,
    extra_style: str = "",
) -> str:
    """Render the shared page shell used by every review mode."""

    return (
        _PAGE_TEMPLATE.replace("__TITLE__", title)
        .replace("__SUBTITLE__", subtitle)
        .replace("__INSTRUCTIONS__", instructions)
        .replace("__SECTIONS__", sections)
        .replace("__STYLE__", _STYLE)
        .replace("__EXTRA_STYLE__", extra_style)
        .replace("__SCRIPT__", _page_script(seed, export_filename))
    )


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


def _sweep_stratum_matches(item: dict[str, Any], name: str) -> bool:
    if name == "candidate_facing":
        return bool(item.get("candidate_facing"))
    return str(item.get("family")) == name


def sample_sweep_labels(
    items: Sequence[dict[str, Any]],
    *,
    force_ids: frozenset[str] = SWEEP_FORCE_IDS,
) -> list[dict[str, Any]]:
    """Return the deterministic stratified sweep sample, in file order.

    Forced ambiguous ids are included first within their matching stratum, then
    the remaining slots are filled in file order.  Items already selected in an
    earlier stratum are not repeated.
    """

    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()

    for name, count in SWEEP_STRATA:
        pool = [item for item in items if _sweep_stratum_matches(item, name)]
        chosen: list[dict[str, Any]] = []
        chosen_ids: set[str] = set()

        for item in pool:
            item_id = str(item.get("id"))
            if item_id in force_ids:
                chosen.append(item)
                chosen_ids.add(item_id)

        for item in pool:
            if len(chosen) >= count:
                break
            item_id = str(item.get("id"))
            if item_id in chosen_ids or item_id in selected_ids:
                continue
            chosen.append(item)
            chosen_ids.add(item_id)

        for item in chosen:
            item_id = str(item.get("id"))
            if item_id not in selected_ids:
                selected.append(item)
                selected_ids.add(item_id)

    return selected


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


def _facing_label(value: Any) -> str:
    return "candidate-facing" if value else "not candidate-facing"


def _sentence_badges(item: dict[str, Any], *, is_eval: bool = False) -> list[str]:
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
    return badges


def _sentence_body(entry: dict[str, Any]) -> str:
    item = entry["item"]
    sentence = entry.get("sentence")
    text = entry.get("text")

    if text is not None and sentence is not None:
        return render_annotated(
            text,
            int(sentence["start"]),
            int(sentence["end"]),
            item.get("concept_spans") or [],
            item.get("constraint_spans") or [],
        )
    if sentence is not None:
        return f'<strong class="sentence">{html.escape(str(sentence.get("sentence", "")))}</strong>'
    return '<em class="missing">Sentence lookup unavailable.</em>'


def _pair_body(item: dict[str, Any]) -> str:
    return (
        f'<p class="hypothesis"><span class="label">Hypothesis:</span> '
        f'{html.escape(str(item.get("hypothesis", "")))}</p>'
        '<blockquote class="evidence"><span class="label">Evidence:</span> '
        f'{render_quote(str(item.get("evidence", "")), item.get("gold_quote"))}</blockquote>'
    )


def _sentence_card(
    index: int,
    entry: dict[str, Any],
    section: str,
    *,
    is_eval: bool = False,
) -> str:
    item = entry["item"]

    badges = _sentence_badges(item, is_eval=is_eval)

    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        f'data-section="{SECTION_NAMES[section]}">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<div class="jd-context">{_sentence_body(entry)}</div>'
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
        f"{_pair_body(item)}"
        f"{_decision_html()}"
        "</article>"
    )


def _corrections_sentence_card(index: int, entry: dict[str, Any]) -> str:
    item = entry["item"]
    facing = _facing_label(item.get("candidate_facing"))
    family = str(item.get("family", "other"))
    framing = (
        "You flagged this; it is now labeled "
        f"{html.escape(facing)}/{html.escape(family)} — do you agree with the correction?"
    )
    badges = _sentence_badges(item, is_eval=bool(entry.get("is_eval")))

    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        'data-section="corrections">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<p class="framing">{framing}</p>'
        f'<div class="jd-context">{_sentence_body(entry)}</div>'
        f"{_decision_html()}"
        "</article>"
    )


def _corrections_pair_card(index: int, item: dict[str, Any]) -> str:
    status = str(item.get("gold_status", "unverifiable"))
    status_class = STATUS_CLASSES.get(status, "status-unverifiable")
    badges = [
        _badge(f"category: {item.get('category', 'unknown')}", "category"),
        _badge(f"gold: {status}", status_class),
    ]
    framing = (
        f"The verdict was corrected to {html.escape(status)} per your review — confirm?"
    )
    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        'data-section="corrections">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<p class="framing">{framing}</p>'
        f"{_pair_body(item)}"
        f"{_decision_html()}"
        "</article>"
    )


def _sweep_card(index: int, entry: dict[str, Any]) -> str:
    item = entry["item"]
    task = entry.get("task") or {}

    old_family = str(task.get("current_family", "unknown"))
    old_facing = _facing_label(task.get("current_facing"))
    new_family = str(item.get("family", "other"))
    new_facing = _facing_label(item.get("candidate_facing"))
    framing = (
        f"Relabeled {html.escape(old_family)}/{html.escape(old_facing)}"
        f"->{html.escape(new_family)}/{html.escape(new_facing)} — agree?"
    )
    badges = _sentence_badges(item)

    return (
        f'<article class="card" data-item-id="{html.escape(str(item.get("id", "")), quote=True)}" '
        'data-section="sweep_relabels">'
        '<div class="card-head">'
        f'<span class="index">#{index}</span>'
        f'<div class="badges">{"".join(badges)}</div>'
        "</div>"
        f'<p class="framing">{framing}</p>'
        f'<div class="jd-context">{_sentence_body(entry)}</div>'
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


def _apply_correction(
    base: dict[str, Any], overlay: dict[str, Any]
) -> dict[str, Any]:
    """Merge one review overlay onto its base label."""

    merged = dict(base)
    for key, value in overlay.items():
        if key in {"split", "remove_concept_spans_matching"}:
            continue
        merged[key] = value

    removed = {str(value).lower() for value in overlay.get("remove_concept_spans_matching") or []}
    if removed:
        kept = []
        for span in merged.get("concept_spans") or []:
            span_text = str(span.get("text", "")).lower()
            if any(value in span_text or span_text in value for value in removed):
                continue
            kept.append(span)
        merged["concept_spans"] = kept

    return merged


def _load_base_labels(
    labels_path: str | Path, eval_labels_paths: Sequence[str | Path]
) -> dict[str, dict[str, Any]]:
    base = _index_by_id(load_items(labels_path))
    for path in eval_labels_paths:
        base.update(_index_by_id(load_items(path)))
    return base


def build_corrections(
    *,
    corrections_path: str | Path = CORRECTIONS_PATH,
    labels_path: str | Path = LABELS_PATH,
    sentences_path: str | Path = SENTENCES_PATH,
    texts_path: str | Path = TEXTS_PATH,
    pairs_path: str | Path = PAIRS_PATH,
    eval_labels_paths: Sequence[str | Path] = EVAL_LABEL_PATHS,
    eval_sentences_path: str | Path = EVAL_SENTENCES_PATH,
    eval_texts_path: str | Path = EVAL_TEXTS_PATH,
    sweep_labels_path: str | Path = SWEEP_LABELS_PATH,
    sweep_tasks_path: str | Path = SWEEP_TASKS_PATH,
    seed: int = 7,
) -> str:
    """Render the review-driven corrections page HTML."""

    corrections = json.loads(Path(corrections_path).read_text(encoding="utf-8"))
    base_labels = _load_base_labels(labels_path, eval_labels_paths)

    train_sentences = _index_by_id(load_items(sentences_path))
    train_texts = _index_texts(load_items(texts_path))
    eval_sentences = _index_by_id(load_items(eval_sentences_path))
    eval_texts = _index_texts(load_items(eval_texts_path))

    correction_entries: list[dict[str, Any]] = []
    for overlay in corrections.get("sentence_labels", []):
        item_id = str(overlay.get("id", ""))
        is_eval = overlay.get("split") == "eval"
        base = base_labels.get(item_id, {"id": item_id})
        label = _apply_correction(base, overlay)
        entry = _resolve_entries(
            [label],
            eval_sentences if is_eval else train_sentences,
            eval_texts if is_eval else train_texts,
        )[0]
        entry["is_eval"] = is_eval
        correction_entries.append(entry)

    pair_index = _index_by_id(load_items(pairs_path))
    pair_entries: list[dict[str, Any]] = []
    for overlay in corrections.get("adjudication_pairs", []):
        item_id = str(overlay.get("id", ""))
        item = dict(pair_index.get(item_id, {"id": item_id}))
        item.update(overlay)
        pair_entries.append(item)

    sweep_labels = load_items(sweep_labels_path)
    sweep_tasks = _index_by_id(load_items(sweep_tasks_path))
    sweep_entries: list[dict[str, Any]] = []
    for label in sample_sweep_labels(sweep_labels):
        item_id = str(label.get("id", ""))
        task = sweep_tasks.get(item_id, {})
        merged = dict(base_labels.get(item_id, {"id": item_id}))
        merged.update(label)
        entry = _resolve_entries([merged], train_sentences, train_texts)[0]
        if entry.get("sentence") is None and task.get("sentence"):
            entry["sentence"] = {"sentence": task["sentence"]}
        entry["task"] = task
        sweep_entries.append(entry)

    correction_cards = "".join(
        _corrections_sentence_card(index, entry)
        for index, entry in enumerate(correction_entries, start=1)
    ) + "".join(
        _corrections_pair_card(index, item)
        for index, item in enumerate(
            pair_entries, start=len(correction_entries) + 1
        )
    )
    sweep_cards = "".join(
        _sweep_card(index, entry)
        for index, entry in enumerate(sweep_entries, start=1)
    )

    sections = "\n".join(
        [
            _section_html(
                "direct-corrections",
                f"Direct review corrections ({len(correction_entries)})",
                "Each card restates the corrected label and, for sentence items, the annotated "
                "sentence. Judge whether the correction is right.",
                correction_cards,
            ),
            _section_html(
                "sweep-relabels",
                "Sweep relabels (sample of 220)",
                "Old labels come from the sweep task snapshot; new labels are the current sweep "
                "output. Each card shows the annotated sentence and the relabel to confirm.",
                sweep_cards,
            ),
            _section_html(
                "review-controls",
                "Recording decisions",
                "For each item choose Agree, Disagree, or Unsure. Disagree accepts an optional note. "
                "Unanswered items export as &ldquo;skipped&rdquo;. Export saves "
                f"<code>{CORRECTIONS_EXPORT}</code>. Nothing leaves this page.",
                '<div class="bottom-export">'
                '<button type="button" class="export-btn" id="export-section">Export decisions</button>'
                "</div>",
            ),
        ]
    )

    subtitle = (
        f"{len(correction_entries)} corrections &middot; {len(pair_entries)} pair corrections "
        f"&middot; {len(sweep_entries)} of {len(sweep_labels)} sweep relabels &middot; seed {seed}"
    )
    instructions = (
        "For each item choose <strong>Agree</strong>, <strong>Disagree</strong>, or "
        "<strong>Unsure</strong>. Disagree accepts an optional note. Unanswered items export as "
        "&ldquo;skipped&rdquo;. Nothing leaves this page."
    )

    return _render_page(
        title="Scanner2 corrections review",
        subtitle=subtitle,
        instructions=instructions,
        sections=sections,
        seed=seed,
        export_filename=CORRECTIONS_EXPORT,
        extra_style=_CORRECTIONS_EXTRA_STYLE,
    )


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

    sections = "\n".join(
        [
            _section_html(
                "sentence-labels",
                "Sentence labels (train)",
                "Yellow marks are concept spans; blue-underlined text is constraint spans. "
                "The target sentence is shaded.",
                sentence_cards,
            ),
            _section_html(
                "adjudication-pairs",
                "Adjudication pairs",
                "Green highlight marks the gold quote inside the evidence when one is present.",
                pair_cards,
            ),
            _section_html(
                "eval-labels",
                "Held-out eval labels",
                "Same rendering as the training labels, resolved against the eval JD texts.",
                eval_cards,
            ),
        ]
    )

    subtitle = (
        f"{total} items &middot; {len(sentence_entries)} sentence labels, "
        f"{pair_count_total} adjudication pairs, {len(eval_entries)} eval labels "
        f"&middot; seed {seed}"
    )
    instructions = (
        "For each item choose <strong>Agree</strong>, <strong>Disagree</strong>, or "
        "<strong>Unsure</strong>. Disagree accepts an optional note. Unanswered items export as "
        "&ldquo;skipped&rdquo;. Nothing leaves this page."
    )

    return _render_page(
        title="Scanner2 corpus review",
        subtitle=subtitle,
        instructions=instructions,
        sections=sections,
        seed=seed,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build-review-page",
        description="Build a self-contained HTML review page for Scanner2 corpus samples.",
    )
    parser.add_argument(
        "--mode",
        choices=("sample", "corrections"),
        default="sample",
        help="page mode: sampled corpus review (default) or review corrections",
    )
    parser.add_argument("--seed", type=int, default=7, help="deterministic sampling seed")
    parser.add_argument("--sentence-count", type=int, default=50, help="sentence labels to sample")
    parser.add_argument("--pair-count", type=int, default=30, help="adjudication pairs to sample")
    parser.add_argument("--eval-count", type=int, default=10, help="held-out eval labels to sample")
    parser.add_argument("--out", default=None, help="output HTML path")
    args = parser.parse_args(argv)

    if args.mode == "corrections":
        page = build_corrections(seed=args.seed)
        default_out = DEFAULT_CORRECTIONS_OUT
    else:
        page = build_review(
            seed=args.seed,
            sentence_count=args.sentence_count,
            pair_count=args.pair_count,
            eval_count=args.eval_count,
        )
        default_out = DEFAULT_OUT

    out_path = Path(args.out) if args.out else default_out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
