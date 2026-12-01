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


## Decision


## Implementation


## Verification


## Follow-up
