---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6KQ85CVNQAW25NKNAD77D2Y
TYPE: bug
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: M
OWNER: null
CONFIDENCE: Medium
TAGS:
- preview
- pagination
- tailoring
RELATIONS:
  related:
  - BUG-01M6KPJGR29CRDYGBC1VEP670H
  - FEAT-01M14X2CGQY2MK88RA8C334X7B
AFFECTS:
  files:
  - web/src/features/builder/components/preview/UserTemplateRenderer.tsx
  - web/src/features/builder/components/preview/pagePagination.ts
  - web/src/features/builder/hooks/useBuilderDocumentLoader.ts
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T16:46:05.211873+00:00'
UPDATED_AT: '2026-11-04T16:46:05.211873+00:00'
---

# Investigate two-page editor view for one-page canonical tailoring draft

## Background

User sees two pages in the builder for the submitted draft. Stored canonical PDF and saved owner evaluation both contain one page with matching PDF digest; persisted candidate and live template match the evaluated inputs. Actual UserTemplateRenderer reproduction with these saved inputs displays one page. The live browser state remains unavailable; do not claim the discrepancy is fixed.

## Investigation

The user confirmed the editor URL points to the actual submitted draft.
Read-only comparison found matching agent and owner evaluation PDF digests
and one-page counts. The live template manifest matches the frozen manifest.
Persisted and evaluated candidates produce byte-identical canonical HTML
after normalizing omitted optional nulls. The builder load path forwards saved
sections and customizations directly to the renderer.

An isolated local Chromium reproduction using the actual UserTemplateRenderer
shows one page for both saved draft and corrected candidate. The draft frame
is 1122.52 CSS px tall, body scroll height is 1065 px, content bottom is
1017.38 px, and no pagination spacers are inserted. The candidate has five
sections and nine entries. The scroll-height rounding hypothesis was tested
and did not reproduce: the paginator reads body scroll height, which is below
one page, rather than the rounded root viewport height.

## Decision

Keep the report open. Do not attribute the observed two-page editor state to
CV compression, template drift, or a rounding defect without reproducing it.
Do not change the paginator speculatively or treat a verified one-page PDF as
proof that the user's live editor display is correct.

## Implementation


## Verification

The saved canonical PDF is one-page A4; the actual editor component reproduced
one page from the same saved data and live template. No runtime source files
were changed as part of this investigation. Temporary artifacts contain user
material and remain outside the repository.

## Follow-up

Capture the actual browser's rendered state or unsaved draft inputs if the
editor discrepancy persists, then reproduce before choosing a UI fix.
