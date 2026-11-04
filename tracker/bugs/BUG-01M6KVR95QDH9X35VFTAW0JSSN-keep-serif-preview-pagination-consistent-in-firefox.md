---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6KVR95QDH9X35VFTAW0JSSN
TYPE: bug
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS:
- preview
- fonts
- firefox
RELATIONS:
  supersedes:
  - BUG-01M6KQ85CVNQAW25NKNAD77D2Y
  related:
  - BUG-01M6KVJRC91Y4P3FAR61KN8W5S
AFFECTS:
  files:
  - api/app/document_schema/models.py
  - api/app/services/renderer/html_values.py
  - api/app/scanner/service.py
  - api/tests/test_serif_font_consistency.py
  - api/tests/test_scanner_backfill.py
  - web/src/generated/schema.ts
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T18:04:47.671933+00:00'
UPDATED_AT: '2026-11-04T18:04:47.671933+00:00'
---

# Keep serif preview pagination consistent in Firefox

## Background

Reproduced the reported two-page editor preview in Firefox 155 at 100% while the canonical Chromium PDF was one page. Generic serif resolved to wider Noto Serif in Firefox and Liberation Serif in PDF. Added a named Times New Roman fallback before generic serif, normalized legacy stacks, preserved section styles and pagination, and verified the submitted and expanded CV in Firefox. Added real browser font-geometry regressions and renderer freshness versioning.

## Investigation

The user's browser was Firefox at 100% zoom. Earlier Chromium-only
reproductions had correctly shown one page but did not cover Firefox's serif
fallback. A fresh Firefox 155 profile running the actual UserTemplateRenderer
reproduced two pages from the same canonical HTML: content bottom was about
1218 CSS px and body scroll height 1266 px. Canvas metrics matched Noto Serif,
while the canonical PDF embedded Liberation Serif. This was real text wrapping,
not a rounded viewport-height or page-counter defect.

An explicit Times New Roman fallback before generic serif made the same
Firefox preview one page, with content bottom about 1025 px and scroll height
1073 px. No page-counter or content edits were needed for the submitted CV.

## Decision

Preserve preferred Georgia/Crimson faces and add a named fallback before
generic serif. Apply it to global, section typography and legacy section font
paths. Keep existing inline-style safety and fixed page geometry intact.

## Implementation

Extended the closed safe font-stack vocabulary and renderer token map with
Georgia, Crimson, Times New Roman, serif. Normalized explicit serif and legacy
resolved stacks in the HTML formatter. The multi-word family is valid unquoted
CSS, which preserves the renderer's quote-rejecting inline style boundary.
Bumped PDF_RENDERER_VERSION to v10, updated freshness coverage, and regenerated
the TypeScript schema through codegen.

The first quoted implementation caused inline section styles to be omitted;
existing typography and page-break tests caught it. The final unquoted stack
retains the five section style declarations and all author overrides.

## Verification

- 124 renderer, PDF/readability, freshness and tailoring context/contract tests
  passed after the serialization correction.
- Three new real-Chromium tests vary generic serif preferences and compare
  actual line widths, line positions and paragraph height for global, section
  typography and legacy stack paths. All pass with the named fallback; an
  in-memory simulation of the old stack fails all three. Computed font-family
  checks also prevent a dropped section style from falsely passing as sans.
- Actual Firefox screenshots of both the submitted and expanded CV show one
  page, readable contact rows and retained metadata. Private artifacts stay
  outside the repository.
- Final runtime HTML was mounted through UserTemplateRenderer in Firefox 155
  and Chromium at desktop 1280x1400 and mobile 390x844. Both CVs stayed at one
  page with zero spacers. Content bottom ranged from 1007.8 to 1024.6 CSS px
  within A4's 1122.52 px height. Section text retained 14px/19.6px typography
  and the independent heading stack. Narrow-screen scaling preserved the
  fixed iframe layout width. Browser sessions were closed after verification.
- Existing preview pagination/oversized/mobile regression harness, frontend
  typecheck and architecture checks, Ruff, codegen check and release smoke
  passed. The smoke gate used its isolated database. Skill/bundle checks pass.

## Follow-up

The live preview still uses its documented approximation for oversized entries
and browser print fragmentation. This change resolves the reported serif
fallback mismatch rather than replacing that preview architecture.
