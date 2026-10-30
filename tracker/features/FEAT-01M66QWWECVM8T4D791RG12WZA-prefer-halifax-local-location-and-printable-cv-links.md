---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M66QWWECVM8T4D791RG12WZA
TYPE: feature
STATUS: DONE
PRIORITY: null
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS:
  related:
  - FEAT-01M66M99XR2H9YKNTYX8SM6DQ4
  - FEAT-01M66MPXWB7YXA8MKKAH08VZY3
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - api/app/services/renderer/builders/profile.py
  - api/app/services/renderer/html_renderer/html_document.py
  - api/app/scanner/service.py
  - api/tests/test_builders.py
  - api/tests/test_html_renderer.py
  - api/tests/test_pdf_readability.py
  - api/tests/test_profile_contact_layout.py
  - api/tests/test_scanner_backfill.py
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T15:47:16.556654+00:00'
UPDATED_AT: '2026-10-30T15:47:16.556654+00:00'
---

# Prefer Halifax-local location and printable CV links

## Background

Record the user's preference to show profile location only for jobs explicitly located in Halifax, Nova Scotia. Require visible printable URL labels and remove automatic platform-name shortening. Use compact contact defaults that fit full addresses and phone without location. Sync repository guidance to the installed tailoring skill.

## Investigation


## Decision


## Implementation

User confirmed that location means the job's location: show Halifax, NS only
for explicitly Halifax-based jobs; otherwise omit profile location and
relocation note. Saved profile remains unchanged. Skill requires printable
compact URL text and forbids invented short redirects. Removed renderer
platform-name substitution. Default contact size is 8.25 pt to fit email,
phone, website and full social addresses on A4; explicit sizes still win.
Repository skill and installed skill files were synchronized. Renderer v8
invalidates old PDF fingerprints.

## Verification

Skill validator and all three Node test files passed. 16 real browser/PDF
geometry and readability tests passed across templates. Builder/HTML tests
passed; release smoke passed. Generated an updated one-page review PDF.

## Follow-up
