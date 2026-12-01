"""Deterministic adversarial adjudication pairs: the benchmark's failure grammar, expanded.

Stage A of the training-corpus plan. The templates below reproduce the failure
categories found in ``tests/fixtures/scanner/semantic-evidence/cases.json`` and
expand them over a fixed term pool. Every pair is generated locally from
strings, so the corpus is free, reproducible, and never touched by an LLM.

``seed`` exists only so callers can pass a stable keyword argument. The
generator contains no randomness and the value is intentionally unused: the
same ``count`` produces byte-identical items regardless of ``seed``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from app.scanner.engine.contracts import EvidenceStatus

CORPUS_VERSION = "scanner2-corpus-v1"
CORPUS_KIND = "adjudication_pairs"
CORPUS_SOURCE = "adversarial-template-v1"

# Real technology terms first, then a few non-tech skills. The ESCO fixture's
# labels (Kubernetes, PostgreSQL, Python, Docker, CI/CD, technical
# documentation, stakeholder management, React, TypeScript, GraphQL, unit
# testing) are all represented so the term pool overlaps the skill pivot.
TERM_POOL: tuple[str, ...] = (
    "Docker",
    "Kubernetes",
    "PostgreSQL",
    "Python",
    "React",
    "TypeScript",
    "GraphQL",
    "Redis",
    "CI/CD",
    "Terraform",
    "AWS",
    "pytest",
    "Figma",
    "Excel",
    "German",
    "stakeholder management",
    "technical documentation",
    "unit testing",
    "Kafka",
    "Snowflake",
    "dbt",
    "Node.js",
    "Django",
    "FastAPI",
    "SQL",
    "Linux",
    "Java",
    "Go",
    "Rust",
    "accessibility",
)

TEMPLATE_CATEGORIES: tuple[str, ...] = (
    "direct_supported",
    "skills_list",
    "negated",
    "future_intent",
    "partial_scope",
    "unrelated",
    "ambiguous_scope",
    "quantified_supported",
)

_HYPOTHESIS_FORMAT = "The candidate has demonstrated experience with {term}."

_SUPPORTED = EvidenceStatus.SUPPORTED.value
_PARTIAL = EvidenceStatus.PARTIAL.value
_CONFLICTING = EvidenceStatus.CONFLICTING.value
_NOT_EVIDENCED = EvidenceStatus.NOT_EVIDENCED.value
_UNVERIFIABLE = EvidenceStatus.UNVERIFIABLE.value


@dataclass(frozen=True, slots=True)
class PairTemplate:
    """One adversarial sentence pattern.

    ``hypothesis_format`` uses ``{term}``. ``evidence_format`` and
    ``gold_quote_format`` may also use ``{other}``, a deterministic different
    term used by unrelated and bare-skills-list examples.
    """

    category: str
    hypothesis_format: str
    evidence_format: str
    gold_status: str
    gold_quote_format: str | None


def _template(
    category: str,
    evidence_format: str,
    gold_status: str,
    gold_quote_format: str | None,
) -> PairTemplate:
    return PairTemplate(
        category=category,
        hypothesis_format=_HYPOTHESIS_FORMAT,
        evidence_format=evidence_format,
        gold_status=gold_status,
        gold_quote_format=gold_quote_format,
    )


_TEMPLATES: dict[str, tuple[PairTemplate, ...]] = {
    "direct_supported": (
        _template(
            "direct_supported",
            "Implemented {term} in a production system used by multiple teams.",
            _SUPPORTED,
            "Implemented {term}",
        ),
        _template(
            "direct_supported",
            "Used {term} daily to ship customer-facing features.",
            _SUPPORTED,
            "Used {term} daily",
        ),
        _template(
            "direct_supported",
            "Configured {term} for a high-traffic service and documented the setup.",
            _SUPPORTED,
            "Configured {term} for a high-traffic service",
        ),
        _template(
            "direct_supported",
            "Built and maintained {term} tooling for the engineering team.",
            _SUPPORTED,
            "Built and maintained {term} tooling",
        ),
    ),
    "skills_list": (
        _template(
            "skills_list",
            "Skills: {term}, Git, and SQL.",
            _PARTIAL,
            "{term}",
        ),
        _template(
            "skills_list",
            "Core skills: {other}, {term}, and leadership.",
            _PARTIAL,
            "{term}",
        ),
        _template(
            "skills_list",
            "Skills list: {term}; communication; project planning.",
            _PARTIAL,
            "{term}",
        ),
    ),
    "negated": (
        _template(
            "negated",
            "No production experience with {term}, only a personal project.",
            _CONFLICTING,
            "No production experience with {term}",
        ),
        _template(
            "negated",
            "I have never used {term} professionally.",
            _CONFLICTING,
            "I have never used {term} professionally",
        ),
        _template(
            "negated",
            "Did not work with {term} in a paid role.",
            _CONFLICTING,
            "Did not work with {term} in a paid role",
        ),
    ),
    "future_intent": (
        _template(
            "future_intent",
            "Planning to learn {term} next quarter.",
            _NOT_EVIDENCED,
            None,
        ),
        _template(
            "future_intent",
            "I intend to study {term} after my current contract ends.",
            _NOT_EVIDENCED,
            None,
        ),
        _template(
            "future_intent",
            "Hoping to gain hands-on experience with {term} in the coming year.",
            _NOT_EVIDENCED,
            None,
        ),
    ),
    "partial_scope": (
        _template(
            "partial_scope",
            "Followed a {term} tutorial during onboarding.",
            _PARTIAL,
            "Followed a {term} tutorial during onboarding",
        ),
        _template(
            "partial_scope",
            "Completed an introductory {term} course but have not applied it at work.",
            _PARTIAL,
            "Completed an introductory {term} course",
        ),
        _template(
            "partial_scope",
            "Observed {term} work during a short shadowing placement.",
            _PARTIAL,
            "Observed {term} work during a short shadowing placement",
        ),
    ),
    "unrelated": (
        _template(
            "unrelated",
            "Implemented {other} in a production system used by multiple teams.",
            _NOT_EVIDENCED,
            None,
        ),
        _template(
            "unrelated",
            "Used {other} daily to ship customer-facing features.",
            _NOT_EVIDENCED,
            None,
        ),
        _template(
            "unrelated",
            "Configured {other} for a high-traffic service.",
            _NOT_EVIDENCED,
            None,
        ),
    ),
    "ambiguous_scope": (
        _template(
            "ambiguous_scope",
            "The team decided to adopt {term} for the next planning cycle.",
            _UNVERIFIABLE,
            None,
        ),
        _template(
            "ambiguous_scope",
            "Our department is evaluating {term} as part of a broader platform review.",
            _UNVERIFIABLE,
            None,
        ),
        _template(
            "ambiguous_scope",
            "The vendor recommended {term} during the quarterly review.",
            _UNVERIFIABLE,
            None,
        ),
    ),
    "quantified_supported": (
        _template(
            "quantified_supported",
            "Migrated 12 services to {term}, cutting deploy time 40%.",
            _SUPPORTED,
            "Migrated 12 services to {term}, cutting deploy time 40%",
        ),
        _template(
            "quantified_supported",
            "Reduced {term} incidents by 35% across 8 production teams.",
            _SUPPORTED,
            "Reduced {term} incidents by 35% across 8 production teams",
        ),
        _template(
            "quantified_supported",
            "Automated 20 {term} workflows and saved 15 hours per week.",
            _SUPPORTED,
            "Automated 20 {term} workflows and saved 15 hours per week",
        ),
    ),
}

if set(_TEMPLATES) != set(TEMPLATE_CATEGORIES):  # pragma: no cover - import guard
    raise RuntimeError("template categories must match TEMPLATE_CATEGORIES")


def _other_term(term_index: int, template_index: int) -> str:
    """Return a term guaranteed to differ from ``TERM_POOL[term_index]``."""

    span = len(TERM_POOL) - 1
    offset = 1 + (template_index * 7) % span
    return TERM_POOL[(term_index + offset) % len(TERM_POOL)]


def build_pairs(count: int = 3000, *, seed: int = 0) -> list[dict[str, object]]:
    """Build ``count`` labeled adjudication pairs.

    Categories cycle in ``TEMPLATE_CATEGORIES`` order. Within a category the
    templates cycle by occurrence, while the term is always
    ``TERM_POOL[index % len(TERM_POOL)]``. ``seed`` is accepted for signature
    stability and is unused; output is deterministic.
    """

    if count < 0:
        raise ValueError("count must be non-negative")

    del seed  # Documented as unused; no randomness exists in this generator.
    category_count = len(TEMPLATE_CATEGORIES)
    term_count = len(TERM_POOL)
    pairs: list[dict[str, object]] = []

    for index in range(count):
        category = TEMPLATE_CATEGORIES[index % category_count]
        templates = _TEMPLATES[category]
        occurrence = index // category_count
        template_index = occurrence % len(templates)
        template = templates[template_index]

        term_index = index % term_count
        term = TERM_POOL[term_index]
        other = _other_term(term_index, template_index)

        hypothesis = template.hypothesis_format.format(term=term)
        evidence = template.evidence_format.format(term=term, other=other)
        gold_quote = (
            None
            if template.gold_quote_format is None
            else template.gold_quote_format.format(term=term, other=other)
        )

        pairs.append(
            {
                "id": f"adv-{index + 1:04d}",
                "hypothesis": hypothesis,
                "evidence": evidence,
                "gold_status": template.gold_status,
                "gold_quote": gold_quote,
                "category": category,
            }
        )

    return pairs


def write_corpus(
    path: str | os.PathLike[str],
    *,
    count: int = 3000,
    seed: int = 0,
) -> dict[str, object]:
    """Write the corpus JSON file and return ``{"count": n, "path": str}``."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    items = build_pairs(count, seed=seed)
    payload = {
        "version": CORPUS_VERSION,
        "kind": CORPUS_KIND,
        "source": CORPUS_SOURCE,
        "count": count,
        "items": items,
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"count": count, "path": str(target)}


__all__ = [
    "CORPUS_KIND",
    "CORPUS_SOURCE",
    "CORPUS_VERSION",
    "PairTemplate",
    "TEMPLATE_CATEGORIES",
    "TERM_POOL",
    "build_pairs",
    "write_corpus",
]
