---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6P7VQD12EDW10HHARWSE6B0
TYPE: bug
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: L
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  supersedes:
  - BUG-01M6MDZV0T2MTMYTD4P52QR09D
AFFECTS:
  files:
  - api/app/http_schemas/application.py
  - api/app/routes/applications.py
  - api/app/services/application.py
  - api/app/scanner/extraction.py
  - api/app/scanner/freshness.py
  - api/app/scanner/matching.py
  - api/app/scanner/pdf_recovery.py
  - api/app/scanner/quality.py
  - api/app/scanner/service.py
  - api/tests/test_scanner_application_api.py
  - api/tests/test_scanner_support_regressions.py
  - api/tests/test_scanner_backfill.py
  - api/tests/test_scanner_extraction.py
  - api/tests/test_scanner_independent_analyses.py
  - api/tests/test_tailoring.py
  - api/tests/test_tailoring_v10_lifecycle.py
  - web/src/features/applications/types/index.ts
  - web/src/features/applications/domain/scannerReport.ts
  - web/src/features/applications/domain/scannerReport.test.ts
  - web/src/features/applications/domain/list/applicationPresentation.ts
  - web/src/features/applications/components/ApplicationCard.tsx
  - web/src/features/applications/components/ScannerAnalysisDrawer.tsx
  - web/src/features/applications/components/ScannerJobFitBadge.tsx
  - web/src/features/applications/components/detail/ApplicationScannerPanel.tsx
  - docs/verification/2026-11-05-scanner-fit-and-list-contract.md
LINKS: null
VERIFIED_BY: riasat1998
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-05T16:14:52.321962+00:00'
UPDATED_AT: '2026-11-05T16:14:52.321962+00:00'
---

# Repair scanner interpretation and missing application fit scores

## Background

Repaired compact list scanner metadata, explicit unavailable states, and confirmed extraction, matching, quality and PDF-label regressions. Full backend suite: 1128 passed and 1 skipped; release smoke passed. See docs/verification/2026-11-05-scanner-fit-and-list-contract.md.

## Investigation

The compact list DTO discarded scanner metadata and several application fields
that its frontend type required. Opening a detail populated a score temporarily;
list refresh removed it. Separate stored null scores arose from requirements
that the matcher could not reliably assess. Real-model rollback checks confirmed
lost section classification and several false degree, action and link findings.

## Decision

Share freshness logic between list and detail, return compact semantic summaries,
and distinguish unavailable scores from never-scanned applications. Repair the
confirmed interpretation errors with positive and negative controls. Preserve
the confidence gate and do not credit unsupported role experience.

## Implementation

Extractor v14, matcher v6, quality v3 and PDF analysis v4. No schema migrations.
Details and limits are in the linked verification document.

## Verification

Full backend suite: 1,128 passed, one skipped. Focused scanner suite: 99 passed.
Frontend report tests, typecheck, lint, architecture fixtures/checks, codegen,
tailoring helper tests, Ruff and release smoke passed. Existing frontend lint
and tracker fork warnings remain unchanged.

Refreshed 56 saved reports with zero failures; two applications lack usable
linked CVs. Actual list/detail responses agree for every application. Input
hashes confirm unchanged applications, CVs, Library, profile and frozen contexts.
There are 36 numeric scores and 20 explicitly withheld scores.

## Follow-up

Opaque responsibilities can still leave a report below the unchanged 70%
evaluability threshold. Such requirements remain explicitly unevaluable; their
absence is not asserted as a candidate gap. Frozen tailoring sessions retain
their original context.
