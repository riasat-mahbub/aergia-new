---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M8QGVF7KR8GFDV9PTC143ZRA
TYPE: feature
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: XL
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  supersedes:
  - FEAT-01M8PXXW15FY9XHT50ZZY5Q0RT
AFFECTS: null
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-12-01T00:42:39.219548+00:00'
UPDATED_AT: '2026-12-01T00:42:39.219548+00:00'
---

# FEAT-01M8PXXW15FY9XHT50ZZY5Q0RT

## Background

Final legacy scanner deletion (cutover completion): removed app/scanner/extraction.py (3,026 lines), app/scanner/matching.py (1,723 lines), app/services/requirement_extractor.py (1,461 lines), and app/scanner/analysis_links.py (96 lines). ScannerService now always uses the scanner2 extractor/matcher; scanner2_mode and the shadow side-band are gone, freshness compares only the scanner2 runtime identity, and MATCHER_VERSION is retired in favour of runtime digests. Kept skills.py and relevance_taxonomy.py because lexical.py and quality.py still consume them. Benchmark CLI drops the 'scanner' backend (choices lexical/nli/local-json/plugin; default lexical) and existing_scanner_assessor. Deleted the legacy extractor/matcher test files and fixtures; kept and repointed tests covering kept modules using tests/scanner_fixtures.py deterministic scanner2 classifier. API suite 1058 passed; ruff clean; zero imports of the deleted modules.

## Investigation


## Decision


## Implementation


## Verification


## Follow-up
