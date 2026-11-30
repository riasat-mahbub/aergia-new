---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M8PXXW15FY9XHT50ZZY5Q0RT
TYPE: feature
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: XL
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS: null
AFFECTS: null
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-30T19:11:54.917350+00:00'
UPDATED_AT: '2026-11-30T19:11:54.917350+00:00'
---

# Scanner v2: small-model evidence pipeline

## Background

Architecture per session plan: keep scanner.requirements/results contracts, aggregation.py, scoring.py, freshness and audit CLI. New package app/scanner2 with evidence index over Library payloads, ESCO pivot module, deterministic validators, model registry, classifier/retrieval/adjudication adapters (fake-backed until W4 training), then extractor/matcher assembly. Waves: W0 contracts+tests, W1 deterministic foundations (4 parallel), W2 adapter seams (3 parallel), W3 assembly (sequential), W4 corpus+training (user-approved spend), W5 cutover+rescan.

## Investigation

Full audit of app/scanner (extraction 3026 lines, matching 1870, constraint_matching, scoring, semantic_evidence, hybrid_fit) plus the Sept baseline doc in benchmarks/job-requirements/current-architecture.md. Root cause of weak practical results: semantic interpretation lives in ~400 hand-curated regex/dict entries; GLiNER is used zero-shot; the FTS/fuzzy fallback has no spans and bypasses negation gates; unrecognized headings silently drop requirements.

## Decision

Invert responsibility: small models generate meaning, deterministic rules verify it. Keep the shared contracts (scanner.requirements, scanner.results, aggregation.py, scoring.py); build a new app/scanner2 package: fine-tuned obligation classifier (W4), ESCO skill pivot as data, hybrid BM25+embedding retrieval, guarded NLI adjudication promoted from the shadow judge, deterministic constraint checks, hard cutover after training with rescan-via-backfill (no score migration). Implementation delegated to deepseek-v4.1-flash subagents against frozen contracts and spec'd tests; orchestrator reviews diffs and runs gates.

## Implementation

Waves W0-W3 complete (subagent-built, orchestrator-gated):
- W0: app/scanner2/contracts.py — frozen contracts (SentenceUnit, ObligationClassification, EvidenceClaim, CandidateEvidenceIndex, SkillResolution, AdjudicationVerdict, ModelDescriptor, adapter Protocols), re-exporting scanner.requirements/results types.
- W1: evidence_index.py (Library payloads -> quote-anchored sentence claims, deterministic hashes, limits+warnings); esco_pivot.py (data-driven skill resolution: exact 1.0 / token-subset 0.8 / optional embedding tier, fixture vocab); validators.py (validate_classification exact-offset checks, parse_constraint_span -> typed Constraints reusing constraint_matching); model_registry.py + additive config.py settings block (scanner2_mode off/shadow/on, pinned model fields, RRF weights).
- W2: classifier.py (Trained adapter raising until W4 weights, deterministic Fake, conservative Fallback); retrieval.py (tech-term-safe tokenizer keeping ci/cd and c++, in-process BM25 k1=1.5 b=0.75, RRF fusion, per-index claim vector cache); adjudication.py (GuardedAdjudicator wrapping EvidenceJudge: exact-quote validation -> invalid_evidence downgrade, negation-context guard SUPPORTED->CONFLICTING, ModelUnavailable short-circuit, FakeAdjudicator).
- W3: extractor.py (deterministic segmentation with exact offsets + heading hints, classifier-driven assembly into RequirementExtraction, 100-requirement cap -> status partial); matcher.py (document corpus via flatten_cv_text, per-leaf retrieval+adjudication, Evidence bundles with method MODEL_INFERENCE, constraint placeholder seam, aggregation via shared evaluate_requirement); pipeline.py (Scanner2Pipeline end-to-end -> scored SemanticAnalysis; failed extraction short-circuits). One approved additive edit: EvidenceMethod.MODEL_INFERENCE in results.py.

## Verification

cd api && .venv/bin/pytest -q -> 1365 passed, 1 skipped (baseline 1336 pre-W2; scanner2 suite: 101 tests green). .venv/bin/ruff check . clean. Full suite re-run after each wave gate; existing scanner/openapi suites unaffected by the two additive shared-file diffs (config.py settings, results.py enum value).

## Follow-up

W4 (user-approved): distillation corpus generation via offline LLM, fine-tune classifier + NLI on GPU, pin revisions in config, download full ESCO vocabulary to data/esco_skills.json, extend benchmark as promotion gate. W5 (post-W4): wire Scanner2Pipeline behind scanner2_mode, hybrid-fit adaptation, delete legacy ladder + services/relevance.py, version bump, rescan via scanner-backfill, optional frontend additive pass on scannerReport.ts.
