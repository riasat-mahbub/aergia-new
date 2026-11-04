---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6KQABZB737GW6GGZDBJFVG1
TYPE: bug
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: M
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- profile
- pagination
RELATIONS:
  supersedes:
  - BUG-01M6KPJGR29CRDYGBC1VEP670H
  related:
  - BUG-01M6KQ85CVNQAW25NKNAD77D2Y
  - TASK-01M6H9W8G7S6S39D51579QRRFN
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
  - tailoring-skill/skills/aergia-tailor/references/natural-writing.md
  - tailoring-skill/AGENTS.md
  - tailoring-skill/README.md
  - api/app/services/tailoring.py
  - api/app/document_schema/capabilities.py
  - api/tests/test_tailoring_contracts.py
  - api/tests/test_tailoring_v10_lifecycle.py
LINKS: null
VERIFIED_BY: riasat1998
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T16:47:17.483451+00:00'
UPDATED_AT: '2026-11-04T16:47:17.483451+00:00'
---

# Enforce final one-page tailoring and role-relevant profile selection

## Background

Implemented one-page authoring constraint, relevant profile contact selection with immutable values, and project subtitles. Installed docs synchronized. 135 tailoring tests, helper tests, skill/codegen validation and release smoke passed. Corrected local PDF is one page. Live editor discrepancy remains open separately; revised Aergia submission needs a fresh session.

## Investigation

The earlier skill allowed extra pages, required all profile contacts, and
made project subtitles optional. Backend normalization reinserted omitted
contacts. The two-page live editor display remains unreproduced; its separate
open bug preserves the evidence and required follow-up.

## Decision

Meet this user's one-page requirement after all content and spacing changes.
Select relevant contacts without changing their authoritative values, omit
mismatched location unless requested, and add factual project subtitles.

## Implementation

Updated the portable and installed skill documents. Added explicit-empty
scalar/site selection and exact saved-URL social selection in normalization,
with backward-compatible missing-key defaults and capability metadata.
Location remains editable; source records, helper protocol and submission
hash bindings are unchanged.

## Verification

135 tailoring backend tests, all three helper test files, skill validation,
Ruff, codegen check and release smoke passed. The selected-contact lifecycle
test covers preview, submission and owner reevaluation. A corrected local
PDF is one page, uses a single readable relevant contact row, and includes a
project subtitle. Installed documents match the portable files.

## Follow-up

Apply the revised CV through a fresh tailoring session; the prior session
has already submitted. Continue BUG-01M6KQ85CVNQAW25NKNAD77D2Y from the actual
browser state if its two-page display persists. No editor fix is claimed.
