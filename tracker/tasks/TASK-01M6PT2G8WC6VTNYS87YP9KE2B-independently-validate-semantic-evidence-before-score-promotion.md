---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6PT2G8WC6VTNYS87YP9KE2B
TYPE: task
STATUS: PLANNED
PRIORITY: High
SEVERITY: null
EFFORT: L
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  depends_on:
  - TASK-01M6PT8Q1Y3AKWVZ8JAASJ9CPB
AFFECTS:
  files:
  - api/app/scanner/benchmark.py
  - api/app/scanner/semantic_evidence.py
  - docs/verification/2026-11-05-scanner-semantic-evidence.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-05T21:33:08.764649+00:00'
UPDATED_AT: '2026-11-05T21:33:08.764649+00:00'
---

# Independently validate semantic evidence before score promotion

## Background

The local NLI and structured JSON pilot models still award false support on the synthetic corpus. Commission independent annotations and a larger untouched held-out set, improve assessor quality and production latency, and promote model score credit only through a separately reviewed change. Current runtime remains off by default and shadow-only.

## Investigation


## Decision


## Implementation


## Verification


## Follow-up
