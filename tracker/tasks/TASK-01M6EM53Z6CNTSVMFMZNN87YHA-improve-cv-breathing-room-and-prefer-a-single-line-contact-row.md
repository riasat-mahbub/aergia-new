---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6EM53Z6CNTSVMFMZNN87YHA
TYPE: task
STATUS: DONE
PRIORITY: null
SEVERITY: null
EFFORT: XS
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
RELATIONS:
  related:
  - TASK-01M675HWHZE6BJ5PD708H1K3VF
  - TASK-01M3Q8MS3C6J53J2TQAS1FCMV6
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-02T17:15:47.558475+00:00'
UPDATED_AT: '2026-11-02T17:15:47.558475+00:00'
---

# Improve CV breathing room and prefer a single-line contact row

## Background

Persist the user's cross-CV preferences: restore comfortable prose and entry spacing when page space is available, and attempt a readable one-line profile contact/link bar using supported contact-only styling.

## Investigation

The existing page-use guidance allowed tight prose to remain after reaching
one page, despite unused space near the bottom. The contact row also wrapped
without a separate attempt to fit its fields through supported styling.

## Decision

Prefer normal prose line height and restore compressed line/entry spacing
when space permits. Attempt a readable single-line contact row while preserving
all contacts and visible addresses; permit clean wrapping when needed.

## Implementation

Updated the portable and installed skill instructions and CV presentation
reference. Contact-only adjustments remain separate from summary and body
typography. No renderer, editor settings, profile records or existing drafts
were changed.

## Verification

Portable and installed skills pass `quick_validate.py`; `cmp` verifies both
changed installed files match their repository copies. `git diff --check`
passes. Tracker rebuild/validation completes with zero errors and the seven
existing fork warnings. No runtime tests are needed for this guidance-only
change.

## Follow-up

Apply these preferences during future canonical PDF previews.
