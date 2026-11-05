---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6PC01N8CDPKQA4WK038E6VS
TYPE: bug
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: L
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  related:
  - BUG-01M6P7VQD12EDW10HHARWSE6B0
  - TASK-01M6PCPTMAPTKFB2N2H21ZATW2
AFFECTS:
  files:
  - api/app/scanner/audit.py
  - api/app/scanner/extraction.py
  - api/app/scanner/lexical.py
  - api/app/scanner/matching.py
  - api/app/scanner/quality.py
  - api/app/scanner/service.py
  - api/tests/test_scanner_module_audit.py
  - api/tests/test_scanner_audit.py
  - api/tests/test_scanner_extraction.py
  - api/tests/test_scanner_independent_analyses.py
  - api/tests/test_scanner_application_api.py
  - api/tests/test_scanner_backfill.py
  - api/tests/test_tailoring.py
  - api/tests/test_tailoring_v10_lifecycle.py
  - web/src/features/applications/domain/scannerReport.ts
  - web/src/features/applications/domain/scannerReport.test.ts
  - docs/verification/2026-11-05-scanner-module-audit.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-05T17:27:08.200769+00:00'
UPDATED_AT: '2026-11-05T17:27:08.200769+00:00'
---

# Audit scanner uncertainty, lost requirements and cross-branch false positives

## Background

Audit the complete scanner after repeated Could not evaluate reports. Reproduced 21 unavailable scores among 57 current saved reports. Investigate extraction boundaries and headings, semantic uncertainty, lexical identities, constraints, quality, scoring, PDF checks, API persistence, freshness and frontend projection; fix confirmed defects with cross-job controls.

## Investigation

Audited all scanner branches and surrounding API/frontend integration. Captured
the pinned model's spans for 59 saved jobs and replayed 57 unchanged linked CVs.
Found heading/bullet losses, employer-copy leakage, opaque-phrase false gaps,
lexical identity/preference mismatches, eligibility false positives, contract
limit exceptions, presentation false positives and UI uncertainty projection.

## Decision

Repair confirmed reusable defects with positive/negative controls. Keep score
weights, the 70% gate, public contracts, document rendering and frozen sessions
unchanged. Record the bounded matcher's remaining interpretation limits honestly.

## Implementation

Extractor v15, matcher/lexical v7 and quality v4. Added explicit audit availability
counts and a complete verification report. Refreshed 57 derived reports; no CV
or candidate-history edits. Remaining broad interpretation work has its own task.

## Verification

Final backend suite: 1189 passed, one skipped. Frontend scanner tests, lint,
typecheck, architecture fixtures/checks, codegen, helper tests, Ruff and release
smoke passed. Actual list/detail summaries agree across all 59 applications.
All protected application/CV/Library/profile/template/frozen-session hashes match.

## Follow-up

43 numeric and 14 honestly withheld reports remain after refresh, versus 36 and
21 before. No empty or zero-classification reports remain. See the linked audit
for residual interpretation, constraint and boilerplate generalization limits.
