---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6H6PMXF7F2HDHWZTQGR4Q08
TYPE: bug
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: M
OWNER: null
CONFIDENCE: Medium
TAGS:
- renderer
- tailoring
RELATIONS:
  supersedes:
  - BUG-01M6H6AZFQK6BQP0S6ZF20Z314
  related:
  - FEAT-01M66MPXWB7YXA8MKKAH08VZY3
  - TASK-01M6EM53Z6CNTSVMFMZNN87YHA
AFFECTS:
  files:
  - api/app/services/renderer/html_renderer/html_entries.py
  - api/app/services/renderer/builders/projects.py
  - api/app/scanner/service.py
  - api/tests/test_pdf_readability.py
  - api/tests/test_html_renderer.py
  - api/tests/test_scanner_backfill.py
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-03T17:18:25.199227+00:00'
UPDATED_AT: '2026-11-03T17:18:25.199227+00:00'
---

# Keep project links below dates and restore CV spacing before selection

## Background

Project links now use the metadata row below title/date whether a subtitle exists or not. Added PDF geometry coverage for absent subtitles, long URLs and missing dates, plus renderer v9 fingerprint invalidation. Tailoring now has a normal minimum spacing baseline and requires restoration plus omitted-content reconsideration before selection; independent review checks both layouts. Focused renderer, scanner and bundle tests, helper tests, release smoke, frontend checks and skill validation passed; installed skill synchronized.

## Investigation

The no-subtitle project branch appended links beside the date. Existing PDF
fixtures always supplied subtitles. Tailoring guidance described breathing
room without a concrete baseline or explicit omitted-content reconsideration.

## Decision

Use a project metadata row below the title/date regardless of subtitle.
Keep an optional subtitle to its left. Use normal line height (1.4), snug
field gaps (8px) and balanced entry gaps (12px) as this user's normal minimum
tailoring baseline. Restore compressed spacing before reconsidering useful
omitted evidence, render changes, and explain necessary deviations in the
existing review notes. Preserve template defaults and the current protocol,
canonical preview binding, author-pass limits and advisory review status.

## Implementation

Removed the inline project-link fallback, corrected the builder comment and
expanded the existing PDF matrix with subtitle-free and undated long-link
entries. HTML tests cover a project with neither subtitle nor date. Bumped
the renderer fingerprint to v9 so prior render-dependent scans become stale.

Updated the portable skill and presentation/review references. Independent
review now checks project link placement and compressed layout alongside
unused space. Synchronized all three changed files to the installed skill;
no helper scripts, public payloads, source records or template defaults changed.

## Verification

- 12 real-PDF geometry cases passed across all templates, layouts and explicit
  page breaks, including URL targets, wrapping, right edges and body order.
- 113 HTML renderer, builder and resolver/pipeline tests passed.
- 16 scanner backfill, tailoring and skill-bundle tests passed.
- All three Node helper test files passed; portable and installed skill
  validation passed and changed files match byte-for-byte.
- Release smoke passed with an isolated temporary database; full frontend
  lint passed with one existing hook warning, and build/typechecking,
  architecture fixtures/boundaries and codegen checks passed.
- Ruff and git diff checks passed. Parent visually inspected all three
  synthetic template PDFs, including wrapped links without subtitles.
- Tracker rebuild/validation: zero errors and seven pre-existing fork warnings.

## Follow-up

Apply the new spacing restoration and content review during future tailoring
sessions. Existing CV content is not automatically rewritten.
