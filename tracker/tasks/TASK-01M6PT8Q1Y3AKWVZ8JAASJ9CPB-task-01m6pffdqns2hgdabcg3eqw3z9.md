---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6PT8Q1Y3AKWVZ8JAASJ9CPB
TYPE: task
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: L
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  supersedes:
  - TASK-01M6PFFDQNS2HGDABCG3EQW3Z9
AFFECTS:
  files:
  - api/app/config.py
  - api/app/scanner/extraction.py
  - api/app/scanner/constraint_matching.py
  - api/app/scanner/matching.py
  - api/app/scanner/requirements.py
  - api/app/scanner/results.py
  - api/app/scanner/service.py
  - api/app/scanner/freshness.py
  - api/app/scanner/semantic_evidence.py
  - api/app/scanner/benchmark.py
  - api/app/commands/scanner_benchmark.py
  - web/src/features/applications/domain/scannerReport.ts
  - web/src/features/applications/components/ScannerAnalysisDrawer.tsx
  - docs/verification/2026-11-05-scanner-semantic-evidence.md
LINKS: null
VERIFIED_BY: Codex automated checks
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-05T21:36:32.318953+00:00'
UPDATED_AT: '2026-11-05T21:36:32.318953+00:00'
---

# TASK-01M6PFFDQNS2HGDABCG3EQW3Z9

## Background

Implemented source-grounded duty structure, typed constraints, five uncertainty reasons, local semantic shadow adapters and a 14-case/43-criterion benchmark. Full backend 1241 passed/1 skipped, frontend/architecture/codegen/helper checks and release smoke passed. Model pilots failed false-support controls and remain off by default; independent promotion tracked separately. Protected-input snapshot precedes derived-report refresh.

## Investigation


## Decision


## Implementation


## Verification

Full backend: 1,241 passed, one skipped. Follow-up sponsorship edge fix:
111 focused tests passed. Frontend lint/typecheck/projection,
architecture fixtures/boundaries, codegen, tailoring helper tests, Ruff and
release smoke passed. Tracker validation retains seven existing fork warnings.

Canonical-renderer backfill: 57 refreshed, zero failures, two missing linked
CVs. Audit: 57 current, zero stale, 35 numeric and 22 withheld scores. Protected
input hashes match for all 59 applications, 168 CVs, Libraries/entries,
templates, profiles and 99 frozen sessions. Private rollback and aggregate
artifacts are in /tmp/aergia-scanner-semantic-refresh/.


## Follow-up

Independent annotations and model promotion remain planned in
TASK-01M6PT2G8WC6VTNYS87YP9KE2B. Current shadow inference is disabled by default
and cannot contribute score credit. The synthetic corpus is insufficient for
production promotion even if later model candidates pass it.
