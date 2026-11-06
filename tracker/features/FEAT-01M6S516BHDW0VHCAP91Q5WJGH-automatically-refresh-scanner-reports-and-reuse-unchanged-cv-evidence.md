---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M6S516BHDW0VHCAP91Q5WJGH
TYPE: feature
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS:
- scanner
- incremental
- automatic-refresh
RELATIONS:
  related:
  - BUG-01M6P7VQD12EDW10HHARWSE6B0
  - TASK-01M6PT8Q1Y3AKWVZ8JAASJ9CPB
  - TASK-01M6PCPTMAPTKFB2N2H21ZATW2
AFFECTS:
  files:
  - api/app/routes/applications.py
  - api/app/scanner/extraction.py
  - api/app/scanner/matching.py
  - api/app/services/application.py
  - api/app/services/requirement_extractor.py
  - api/tests/test_scanner_incremental.py
  - api/tests/test_scanner_application_api.py
  - web/src/features/applications/hooks/useAutomaticScanner.ts
  - web/src/features/applications/api/applications.ts
  - web/src/features/applications/state/applicationStore.ts
  - web/src/features/applications/components/detail/ApplicationScannerPanel.tsx
  - web/src/features/applications/index.ts
  - web/src/features/builder/hooks/useBuilderApplicationContext.ts
  - web/src/features/builder/BuilderPage.tsx
  - web/scripts/test-scanner-requests.mjs
  - web/scripts/test-tailoring-builder.mjs
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-06T19:23:09.041666+00:00'
UPDATED_AT: '2026-11-06T19:23:09.041666+00:00'
---

# Automatically refresh scanner reports and reuse unchanged CV evidence

## Background

Automatically analyze linked CVs on opening or saved changes, with debouncing and deduplicated requests. Reuse unchanged job extraction and entry-level evidence, preserving full-document constraints and PDF checks. Fence scan persistence against concurrent CV or job changes; keep interpretation uncertainty explicit.

## Investigation

CV saves deliberately invalidated scanner reports without scheduling a refresh.
The builder refreshed only application metadata after saving. Application and
scanner views relied on manual Analyze actions. The legacy relevance path also
invoked the job extractor on each save, so caching only the scanner adapter
would still repeat GLiNER inference. Existing document entries and text fields
already carry the identity and provenance needed for safe reuse.

## Decision

Reuse pure entry-level evidence computations against the existing AST instead
of adding a second document representation. Cache unchanged job interpretation
and model spans in bounded process memory. Recompute document-wide constraints,
aggregation, lexical visibility and PDF checks from the complete current input.
Keep incomplete interpretation explicit; automatic refresh cannot remedy an
unknown semantic concept and must not retry indefinitely for a withheld score.

## Implementation

- Shared GLiNER runtime serializes and caches the last 64 job/label/model/chunk
  inputs. The scanner adapter caches up to 64 normalized interpretations by
  provider, source and model/normalizer version, returning caller-owned copies.
  Failed inference is retryable and is not cached.
- Semantic matching caches up to 4096 unconstrained leaf/entry evaluations,
  including negative matches. Keys contain text, section/entry identities,
  field paths, the full requirement and evaluation date. Mutating cached
  results cannot affect later reports. Moving, removing or disabling content
  updates citations or removes obsolete evidence. Constrained leaves still
  evaluate the full document so dates, durations, degrees and eligibility
  cannot retain credit from an earlier snapshot.
- A one-second debounced hook analyzes linked CVs in the application view and
  builder on opening or after saved changes. Pending owner drafts reevaluate
  against their own frozen session only after a successful save; unsaved edits,
  save errors and stale/unavailable draft contexts do not trigger a scan.
- Concurrent client requests for an application share a promise. A scan
  overtaken by edits gets one follow-up against current saved inputs. Errors
  retain manual retry, while completed but unscorable reports do not loop.
  Background scans do not block job editing through the global saving state.
- The scan service freezes render/match inputs and conditionally persists only
  while application job/CV link and CV revision still match. It returns fresh
  application state, preserving concurrent notes/status changes. The client
  store also ignores scan responses older than application edits already seen.
  Scan rate allowance accommodates automatic requests (30/minute).
- No database migrations, public payload additions, document schema changes,
  new renderer, modified tailoring contexts or acceptance/rejection actions.

## Verification

- Focused incremental/extractor/API tests: 30 passed, including concurrent CV,
  job and CV-link edits, unrelated note edits, reuse of unchanged entries,
  deletion/reordering/negation/disabled sections, full-vs-incremental equality,
  cache isolation, model/label invalidation and retry after extraction failure.
- Browser harness passed automatic linked-CV refresh on open/save, automatic
  owner-draft reevaluation, unsaved-edit suppression, correct frozen session
  selection and existing navigation/save race scenarios.
- Frontend typecheck, lint, scanner projection tests, request coalescing and
  bounded-retry checks, architecture fixtures/boundaries and codegen passed.
- Full backend suite: 1255 passed, one skipped. The first sandbox-restricted
  attempt could not run browser/mock-server cases; the complete rerun with
  local browser/mock-server access passed in 131.52 seconds.
- All three tailoring helper test files passed. Final isolated release smoke
  passed after the concurrent-edit retry correction, including production
  frontend build/typecheck and the live Start/API/auth/PDF gateway checks.
- Ruff and diff checks passed. Tracker rebuild and validation preserve the
  seven pre-existing fork warnings, with no new validation errors.

## Follow-up

Broader requirement interpretation remains tracked separately; this feature
does not lower confidence gates or turn unknown requirements into supported
claims. Caches reset on process restart. Automatic refresh runs while the
relevant editor/application view is mounted; it is not a persistent job queue.
