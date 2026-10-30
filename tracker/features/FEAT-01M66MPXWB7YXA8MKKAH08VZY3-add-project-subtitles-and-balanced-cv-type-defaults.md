---
SCHEMA: 4
FORMAT: project-tracker
ID: FEAT-01M66MPXWB7YXA8MKKAH08VZY3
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
AFFECTS:
  files:
  - api/app/document_schema/capabilities.py
  - api/app/services/renderer/builders/projects.py
  - api/app/services/renderer/html_renderer/html_document.py
  - api/app/services/renderer/html_renderer/html_entries.py
  - api/app/scanner/service.py
  - web/src/shared/cv/sectionData.ts
  - web/src/shared/cv/sectionCatalog.ts
  - web/src/shared/cv-editor/section-editors/projects/ProjectsEditor.tsx
  - web/src/features/builder/domain/customization/fieldsForInstance.ts
  - api/tests/test_builders.py
  - api/tests/test_html_renderer.py
  - api/tests/test_pdf_readability.py
  - api/tests/test_minimal_readability.py
  - api/tests/test_scanner_backfill.py
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T14:51:35.691902+00:00'
UPDATED_AT: '2026-10-30T14:51:35.691902+00:00'
---

# Add project subtitles and balanced CV type defaults

## Background

Optional project subtitles are editable in CV and Library forms and exposed in tailoring capabilities. Render subtitle left and link right on one metadata row; entries without subtitles keep links in the heading instead of reserving a separate row. Balance entry titles and metadata sizing and preserve the profile name hierarchy independently of body size.

## Investigation


## Decision


## Implementation

Optional subtitle requires no database migration. Shared project editor covers
both Library and CV entries; field customization and tailoring capabilities
expose it. Default entry titles follow body size, dates/links/subtitles use
9 pt, and profile names retain 18 pt when section body size changes. Explicit
field sizes still win. Renderer version v7 invalidates prior scan fingerprints.

## Verification

157 renderer, PDF geometry, readability and scanner recovery tests passed.
61 builder and scanner fingerprint tests passed after adding subtitle coverage.
Frontend lint (one existing hook warning), typecheck, architecture fixture and
boundary checks, and codegen check passed. Release smoke passed. Design
detector reported no issues. Visually reviewed the one-page PDF with subtitles
and default sizing; long-URL PDF tests cover every template and layout.

## Follow-up
