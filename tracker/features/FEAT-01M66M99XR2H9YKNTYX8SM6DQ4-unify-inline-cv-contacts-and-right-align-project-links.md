---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M66M99XR2H9YKNTYX8SM6DQ4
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
  - TASK-01M61NAZV2FDYRC8E7EF0YCQ3F
AFFECTS:
  files:
  - api/app/services/renderer/builders/profile.py
  - api/app/services/renderer/html_renderer/html_document.py
  - api/app/services/renderer/html_renderer/html_entries.py
  - api/app/scanner/service.py
  - api/tests/test_builders.py
  - api/tests/test_html_renderer.py
  - api/tests/test_profile_contact_layout.py
  - api/tests/test_pdf_readability.py
  - api/tests/test_scanner_backfill.py
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T14:44:09.272153+00:00'
UPDATED_AT: '2026-10-30T14:44:09.272153+00:00'
---

# Unify inline CV contacts and right-align project links

## Background

Render profile contacts and social links as one inline flow with compact platform labels when visible URLs are disabled. Align project links beneath dates on the right. Preserve explicit typography, custom labels, link destinations and safe narrow-layout wrapping. Verified browser geometry, PDF extraction and release smoke.

## Investigation


## Decision


## Implementation

Contacts use inline flow and uniform inherited typography. Address-shaped
GitHub/LinkedIn labels become platform names when show_urls is false;
custom labels and true destinations remain intact. URL identity handles
trailing slashes. Project links align right below dates without changing
research/certification alignment. Renderer version v6 invalidates old scans.

## Verification

Release smoke passed. Renderer/scanner suite: 163 passed with one new-test
fixture failure, corrected and verified by 62 passing builder/PDF tests.
Final trailing-slash regression: 54 builder/contact geometry tests passed.
Geometry covers the full six-item header, safe narrow wrapping, explicit
font sizing, project link alignment and PDF extraction in all templates.
Visually reviewed a regenerated one-page CV against the supplied PDF.

## Follow-up
