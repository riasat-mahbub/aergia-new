---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M67A7QCBGV5NW87Z2T2AG4R5
TYPE: bug
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  supersedes:
  - BUG-01M679R600GA9RHG0C95TR9N8E
AFFECTS:
  files:
  - api/app/scanner/extraction.py
  - api/app/scanner/matching.py
  - api/app/scanner/service.py
  - api/app/services/relevance_taxonomy.py
  - api/tests/test_scanner_graduate_program.py
  - api/tests/fixtures/scanner/graduate-program/job.txt
  - api/tests/fixtures/scanner/graduate-program/model-spans.json
  - docs/verification/2026-10-30-graduate-scanner-repair.md
LINKS: null
VERIFIED_BY: riasat1998
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T21:07:46.187487+00:00'
UPDATED_AT: '2026-10-30T21:07:46.187487+00:00'
---

# BUG-01M679R600GA9RHG0C95TR9N8E

## Background

Recognized compound qualification/benefit headings, retained data/ML/ETL components, fixed shared degree/diploma fields and parenthetical alternatives, preserved visualization and scale obligations and opaque-fallback uncertainty. Full backend 1087 passed/1 skipped; final scanner351 passed and smoke passed. Selected Bell application rescan validated; see verification report.

## Investigation


## Decision


## Implementation


## Verification

The first 13 public-posting regressions failed before implementation.
Full backend: 1,087 passed, one skipped. Final scanner suite: 351 passed.
Ruff, diff checks and release smoke passed. The selected application's full
rendered rescan passed in rollback mode before the saved-result refresh.

## Follow-up

Frozen tailoring sessions retain historical snapshots; start a new session
when the extractor/matcher upgrade makes an existing context stale. This fix
does not remove genuine missing evidence or adjust the scoring threshold.
