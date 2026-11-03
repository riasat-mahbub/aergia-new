---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6H6AZFQK6BQP0S6ZF20Z314
TYPE: bug
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: M
OWNER: null
CONFIDENCE: Medium
TAGS:
- renderer
- tailoring
RELATIONS:
  related:
  - FEAT-01M66MPXWB7YXA8MKKAH08VZY3
  - TASK-01M6EM53Z6CNTSVMFMZNN87YHA
AFFECTS:
  files:
  - api/app/services/renderer/html_renderer/html_entries.py
  - api/app/services/renderer/builders/projects.py
  - api/app/scanner/service.py
  - api/tests/test_pdf_readability.py
  - api/tests/test_scanner_backfill.py
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-03T17:12:02.807985+00:00'
UPDATED_AT: '2026-11-03T17:12:02.807985+00:00'
---

# Keep project links below dates and restore CV spacing before selection

## Background

A project without a subtitle places its URL beside the date, while compressed tailored CVs can retain tight spacing and omit useful evidence despite unused page area. Keep project links beneath dates and make spacing restoration plus content reconsideration explicit before selection.

## Investigation

The renderer explicitly appended a project link to the title/date flex row
when secondary metadata was absent. The PDF geometry fixtures always supplied
subtitles and therefore did not exercise that fallback. The selected tailored
CV had no project subtitle and reproduced the same-row date/link placement.

The portable and installed skills already asked authors to restore compressed
spacing, but supplied no concrete baseline or explicit omitted-content review
after restoration. The submitted CV kept 4px field gaps and 8px entry gaps
despite substantial bottom whitespace. One-page output and parser success
were treated as sufficient without finishing the page-balancing step.

## Decision

Render project links below the heading/date regardless of optional subtitle.
Keep a supplied subtitle on the left of the link row. Preserve other section
layouts and the document/API schema. Invalidate renderer-dependent scanner
fingerprints for the changed output.

For this user's tailoring, use normal prose line height, snug field gaps and
balanced entry gaps as the normal minimum baseline. Restore compressed
spacing before reconsidering useful omitted evidence, then render any changes
and inspect pagination/readability. Keep the existing preview and author-pass
limits, frozen evidence and canonical selection bindings. Review findings
remain advisory. Do not change global template defaults or existing CV records.

## Implementation


## Verification


## Follow-up
