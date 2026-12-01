---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M8PXXW15FY9XHT50ZZY5Q0RT
TYPE: feature
STATUS: DONE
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

## Cutover complete (2026-11-30)

Full replacement shipped: hybrid-fit removed, legacy relevance path removed, old scanner (extraction.py, matching.py, GLiNER stack) deleted (~10k lines), scanner2 is the sole scan path with content-based freshness. Backfill rescanned all 64 scannable applications on CPU: 0 failures, 0 stale, version census 100% scanner2 (clf digest 60b68f1fa226dabd, nli digest bc5f5b79a0e040c2). Aggregate: 38 numeric / 26 withheld Job Fits (honesty gates), extraction warnings down to 5 total across 64 applications, requirement profile supported=89 / partial=736 / not_evidenced=364 / conflicting=14 / unverifiable=386.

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

Stage A+B+C as previously recorded, plus the review-driven correction pass: corpus corrections applied from two user review rounds (16 sentence labels, 2 pairs, plus the 220-item benefit/company_info/process sweep), classifier retrained on the corrected corpus at 93.2% facing fidelity, corrections re-review 25/29 agree with the 4 disputes resolved per user notes.

Stage D (cutover plumbing, all subagent-built, each step committed):
- ScannerService mode-gated integration (off/shadow/on): scanner2 owns extraction+matching when on, with weights-content runtime version pinning and digest-stamped extractor identity; shadow mode attaches a side-band scanner2 summary to legacy scans; off is byte-identical with zero scanner2 imports at module load.
- Freshness made content-aware for scanner2 results (mode mixes are stale by design, forcing rescans at cutover).
- Deterministic constraint engine ported into the scanner2 path: constraint-span detection at extraction (rules locate typed constraints inside model-classified sentences), years/duration/degree/certification/language/work-auth/geographic/numeric evaluation with the B.Sc. and bare-year date fixes. Live-verified: years constraints flow end-to-end.
- Legacy relevance path deleted end-to-end: services/relevance.py (2,248 lines) + route + DTOs + tests + the frontend API surface (no component ever rendered it). DB columns dormant, no schema change. Old matcher/extraction retained as hybrid-fit dependencies.
- Full suite 1447 passed; web lint/typecheck/architecture/codegen gates green; ./dev.sh --smoke SMOKE OK.

## Follow-up

Cutover activation (user): set SCANNER2_MODE=on (or shadow first for side-band comparison), then rescan existing applications via the scanner-backfill command. Default remains off.

Deferred: hybrid-fit migration off the old matcher (evaluate_semantic_coverage + rule-only extraction are its blocking dependencies; old ladder deletable after); bare "Degree in X" detection (parity with old system); negated-preference marker in the labeling schema; reduced scoring weight for ultra-common-tool requirements; ESCO official CSV upgrade (portal email-link, build_esco_vocab --official-csv); judge overconfidence calibration; library payload narrative-key coverage; span-level family for compound sentences; EscoPivot enrichment of classifier spans.
- Legacy relevance path removed: deleted `api/app/services/relevance.py`, the `/applications/{application_id}/relevance` route, and the application/CV relevance recompute hooks; `Application.relevance` stays as dormant persisted data.

## Follow-up

W4 Stage A+B progress (subagent-built, orchestrator-gated):
- Stage A complete: ESCO vocabulary built (13,826 skills) from the TechWolf Synthetic-ESCO corpus (CC-BY-4.0, HF); official ESCO CSV upgrade path exists via scripts/build_esco_vocab.py --official-csv (needs the portal email-link download for authoritative URIs + alt labels). torch 2.13.0+cu130 + sentence-transformers installed; embedding adapter app/scanner2/embeddings.py; skill alias vectors precomputed on CUDA (13,826 vectors, pinned BAAI/bge-small-en-v1.5@5c38ec7c, manifest sha256 dfc2803d...). Adversarial adjudication corpus generated: 3,000 deterministic pairs (8 categories, byte-reproducible).
- Stage B real-JD tier complete: 54 train / 12 held-out eval JDs exported from applications (raw job_description only — trust boundary enforced in export script); 2,738 train sentences labeled by deepseek-v4.1-flash teacher in 11 batches of ~250; mechanically validated via scripts/validate_sentence_labels.py (substring-span resolution, span-confidence defaulting); 2,722 accepted (99.4%), rejections honest (constraint_unparsed, non_candidate_has_spans). Merged corpus: data/scanner2_corpus/corpus_sentence_labels.json (1,377 candidate-facing / 1,345 non; family+importance distributions in merge summary). Teacher credits spent within the approved 3,000-item cap for this tier.

Remaining:
- Stage B adjudication pairs: construct (obligation x evidence) pairs from labeled corpus + real CV/library prose via scanner2 retrieval (cap 2,000) and teacher-labeled verdicts; plus 2,000 LLM-synthesized-evidence pairs (cap); 3,000 adversarial pairs already done (free).
- Stage C: fine-tune DeBERTa-v3-small obligation classifier on corpus_sentence_labels + esco_skill_sentences; fine-tune/calibrate NLI cross-encoder on adjudication pairs; promotion gate = benchmark harness + 12 held-out eval JDs.
- Stage D (cutover): pin classifier revision in config, flip scanner2_mode, hybrid-fit adaptation, delete legacy ladder + services/relevance.py, rescan via scanner-backfill, optional frontend additive pass on scannerReport.ts.
- User action available anytime: official ESCO portal download (email-link flow) to upgrade the vocabulary with authoritative URIs and alternative labels.
- Hybrid-fit removed end-to-end as a separate replacement path: deleted the `app/hybrid_fit` package, hybrid-fit services/routes/ORM model/HTTP schemas/tests, the frontend feature and `/agent/fit` route, the `fit-review-skill` bundle, its Dockerfile copy, the smoke stage, and the OpenAPI tag; scanner2 is the sole replacement, and the `hybrid_fit_sessions` table remains dormant with no migration.
