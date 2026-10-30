---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6755JM5BXYGH8VQQ3ANKA8E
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
  - BUG-01M66SYYFFZA1YSJ3VMTWDFQD6
AFFECTS:
  files:
  - api/app/scanner/extraction.py
  - api/app/scanner/matching.py
  - api/app/scanner/aggregation.py
  - api/app/scanner/scoring.py
  - api/app/scanner/service.py
  - api/app/services/relevance_taxonomy.py
  - web/src/features/applications/domain/scannerReport.ts
LINKS: null
VERIFIED_BY: riasat1998
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T19:39:12.901253+00:00'
UPDATED_AT: '2026-10-30T19:39:12.901253+00:00'
---

# BUG-01M66SYYFFZA1YSJ3VMTWDFQD6

## Background

Repaired source splitting, reusable concepts, scoped paraphrase matching, entry-local degrees, uncertainty and ANY coverage; 1067 backend tests passed plus final focused negative controls, release smoke, frontend/helper checks and scoped rollback dry run. See docs/verification/2026-10-30-job-fit-repair-completion.md.

## Investigation


## Decision


## Implementation


## Verification

Full backend: 1,067 passed, one skipped. Final review corrections: 107 focused
matching/integration tests passed. Frontend report and architecture checks,
tailoring helper tests and release smoke passed. Captured-model offline audit
and scoped rollback dry run succeeded. See the completion report for limits.

## Follow-up

Persisted rescans remain an explicit rollout action. Frozen tailoring contexts
are immutable and require a new session when their scanner contract is stale.
