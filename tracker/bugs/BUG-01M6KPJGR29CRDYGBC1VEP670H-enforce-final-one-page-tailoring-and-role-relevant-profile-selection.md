---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6KPJGR29CRDYGBC1VEP670H
TYPE: bug
STATUS: PROPOSED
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
  related:
  - TASK-01M6H9W8G7S6S39D51579QRRFN
  - TASK-01M2X6W530N921G9STWMCNC12J
  - BUG-01M6H6PMXF7F2HDHWZTQGR4Q08
  - BUG-01M6KQ85CVNQAW25NKNAD77D2Y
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
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T16:34:15.938816+00:00'
UPDATED_AT: '2026-11-04T16:34:15.938816+00:00'
---

# Enforce final one-page tailoring and role-relevant profile selection

## Background

The authoring skill permits extra pages and mandatory all-profile contacts; project subtitles are optional. User requests one final page after balancing, a compact relevant contact row, project subtitles, and omission of mismatched location. Investigate reported preview/export pagination mismatch.

## Investigation

The prior rewrite still ranked page length as a preference and allowed extra
pages for material evidence. It required preserving every contact rather than
selecting relevant contacts, and it treated project subtitles as optional.
Backend normalization restored all saved contacts even when explicitly
removed from a candidate. The user clarified that two pages were shown in the
editor preview; the saved canonical PDF and owner evaluation both report one
page and share a digest. Further editor investigation is separate from the
authoring requirements.

## Decision

For this user's CVs, one final page is an output constraint unless explicitly
overridden. Restore spacing and add useful evidence only within a verified
one-page result. Select relevant contacts and preserve their authoritative
values; omit mismatched location unless requested. Every included project
receives a factual subtitle. Preserve editable location disclosure and all
existing canonical preview/submission and owner-only decision boundaries.

## Implementation

Updated the main portable skill and all three references, plus README and
subtree instructions. The one-page constraint applies after restoring spacing,
adding evidence and subtitles, and responding to review. A verified one-page
attempt remains the fallback; exhausting preview budget cannot authorize an
overflow submission. Project subtitles explain established relevant facts.

Backend normalization supports explicit empty email/phone values, an empty
website URL that clears both website fields, and an exact saved-URL social
subset. Included contacts retain profile-owned values, labels and icons;
missing keys retain legacy defaults. Empty markers survive normalization,
submission and owner reevaluation. Editable location and saved profile records
remain unchanged. The additive capabilities descriptor documents selection
and participates in frozen-context guard hashing.

Synchronized the installed skill documents. A corrected local CV rendered
through the existing canonical PDF service is one page with baseline spacing,
a normal-sized single-line email/phone/LinkedIn row, no mismatched address or
irrelevant header links, and a factual project subtitle beside the project
link. This local artifact is not a new Aergia submission; the previous session
has already submitted its immutable preview and needs a fresh session to revise.

## Verification

- 135 tailoring backend contract, context, lifecycle, concurrency, quota,
  evaluation, fit-review and bundle tests passed.
- Added normalization/hash-idempotency and legacy-default tests, plus a real
  API lifecycle regression for selection through preview, submit and owner
  reevaluation. Included contact values remain profile-owned.
- All three Node helper test files passed. Skill validation, codegen drift
  check, Ruff, and release smoke passed. Smoke used an isolated test database.
- Inspected the corrected canonical PDF visually and confirmed one page.
- The reported two-page live editor display remains unreproduced and is tracked
  separately in BUG-01M6KQ85CVNQAW25NKNAD77D2Y; no speculative UI fix is claimed.

## Follow-up

Use a fresh session for the corrected Aergia submission. Continue the separate
editor discrepancy investigation from actual live browser state if it persists.
