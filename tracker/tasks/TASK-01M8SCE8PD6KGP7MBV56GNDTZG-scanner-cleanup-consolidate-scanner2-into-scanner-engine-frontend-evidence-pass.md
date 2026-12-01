---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M8SCE8PD6KGP7MBV56GNDTZG
TYPE: task
STATUS: IN_PROGRESS
PRIORITY: null
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS: scanner,refactor
RELATIONS:
  related_to:
    - FEAT-01M8PXXW15FY9XHT50ZZY5Q0RT
    - FEAT-01M8QGVF7KR8GFDV9PTC143ZRA
AFFECTS:
  files:
    - api/app/scanner
    - api/app/scanner2
    - api/tests/scanner2
    - api/tests/scanner_engine
    - api/scripts/scanner2_live_scan.py
    - api/scripts/scanner_live_scan.py
    - web/src/features/applications/types/index.ts
    - web/src/features/applications/domain/scannerReport.ts
    - web/src/features/applications/components/ScannerAnalysisDrawer.tsx
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-12-01T18:04:01.101357+00:00'
UPDATED_AT: '2026-12-01T18:04:01.101357+00:00'
---

# Scanner cleanup: consolidate scanner2 into scanner/engine + frontend evidence pass

## Background

Post-cutover cleanup: fold app/scanner2 into app/scanner/engine (mechanical move + import repoints, zero behavior change), rename tests/scanner2 and scripts/scanner2_live_scan.py, remove the dead semantic_shadow_version mirror in web types, and render constraint observation codes, section-purpose exclusions, and quote-backed excerpts in the applications feature.

## Investigation

Post-cutover recon: `app/scanner2` (19 modules) is the only semantic engine;
`app/scanner` modules consume it from exactly three files (lexical, freshness,
service) and scanner2 modules consume scanner contracts back. 124 Python
references to `app.scanner2` across app/tests/scripts/commands; no references in
web/ or tailoring-skill/. Frontend `ScanResult` mirror had one confirmed-dead
field (`semantic_shadow_version`, backend deleted with the NLI shadow
experiment) and was missing the `RequirementLeaf.constraints` mirror needed to
label constraint observations.

## Decision

- Layout: fold `app/scanner2/*` into `app/scanner/engine/` (one coherent
  package; engine subpackage keeps the ML stack separate from persisted wire
  contracts). Flat alternative rejected.
- Byte-identical invariants: version/digest strings (`scanner2-runtime-v1`,
  `scanner2-extractor-v1`, `scanner2-corpus-v1`, `scanner2-v1;clf=...`),
  settings keys (`scanner2_*`), artifact paths (`models/scanner2/`,
  `data/scanner2_corpus/`), symbol names, and persisted `scanner_result` JSON.
  These are config/persisted contracts, not code organization.
- Also rename `tests/scanner2` -> `tests/scanner_engine` and
  `scripts/scanner2_live_scan.py` -> `scripts/scanner_live_scan.py`.
- Frontend: render constraint observation codes with human labels (humanize
  fallback), employer-only exclusions note, and quote-backed conflicting
  evidence.

## Implementation

Commits on master: 542a4d9 (engine move + 124 import repoints + docstrings),
docs prose touch-ups (README/DEPLOY name the merged engine; artifact paths
verbatim), dead mirror removal (`semantic_shadow_version`), evidence rendering
packet (ScannerConstraint type mirror, observation/kind/purpose label maps,
`Conditions checked` list, exclusions note, quote-backed conflict explanation,
domain tests 16 passing). Each packet implemented by a frozen-spec subagent on
opencode-go/deepseek-v4.1-flash; orchestrator reviewed diffs and re-ran gates.

## Verification

- api: `.venv/bin/pytest -q` -> 1060 passed; `.venv/bin/ruff check .` clean
  (run independently after the move).
- web: lint, typecheck, architecture:test, architecture:check,
  codegen:check, test:scanner-report (16/16) all pass.
- `./dev.sh --smoke` release gate run at close-out.

## Follow-up

- `versions.classification_warning_version` exists in the backend
  `ScannerVersions` but is not yet mirrored in the frontend types (left out
  of scope; harmless since the field is optional in the backend).
- Symbol-level renames (Scanner2Pipeline, build_scanner2_pipeline,
  scanner2_factory) intentionally deferred; they are internal names with zero
  behavior value in renaming.
