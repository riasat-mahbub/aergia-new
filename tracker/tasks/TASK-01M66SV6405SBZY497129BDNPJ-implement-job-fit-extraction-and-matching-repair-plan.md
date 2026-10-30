---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M66SV6405SBZY497129BDNPJ
TYPE: task
STATUS: PLANNED
PRIORITY: High
SEVERITY: null
EFFORT: L
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  related:
  - BUG-01M66SN72BF8QB5D3SSDJBSP6N
AFFECTS:
  files:
  - docs/plans/2026-10-30-job-fit-extraction-and-matching.md
  - api/app/scanner/extraction.py
  - api/app/scanner/matching.py
  - api/app/scanner/aggregation.py
  - api/app/scanner/scoring.py
  - api/app/scanner/service.py
  - api/app/scanner/freshness.py
  - api/app/services/relevance_taxonomy.py
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T16:21:18.080702+00:00'
UPDATED_AT: '2026-10-30T16:21:18.080702+00:00'
---

# Implement job-fit extraction and matching repair plan

## Background

Execute docs/plans/2026-10-30-job-fit-extraction-and-matching.md: anonymized regression baseline, semantic requirement normalization, contextual evidence matching, uncertainty and aggregation checks, versioned rescanning, and release validation. Root bug BUG-01M66SN72BF8QB5D3SSDJBSP6N. Planning only; production scanner logic remains unchanged.

## Investigation


## Decision

Use six ordered packages: regression baseline, extraction repair, contextual
matching, aggregation/uncertainty verification, versioned recalculation, and
release validation. Preserve public payloads and frozen tailoring history.
Avoid candidate-specific keyword patches or score-target tuning. Require
positive, paraphrase, uncertainty and genuine negative controls.

## Implementation


## Verification

Planning document reviewed against current scanner contracts, versioning,
backfill behavior, existing tests and report consumers. No implementation
or live rescan performed. Tracker validation and diff check run for the plan.

## Follow-up
