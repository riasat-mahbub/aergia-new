---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6KTDREH69FBMRAR9PSKKQ8M
TYPE: bug
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- projects
RELATIONS:
  related:
  - TASK-01M6H9W8G7S6S39D51579QRRFN
  - BUG-01M6KQ85CVNQAW25NKNAD77D2Y
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/natural-writing.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T17:41:34.289511+00:00'
UPDATED_AT: '2026-11-04T17:41:34.289511+00:00'
---

# Restore distinct project contributions after CV compression

## Background

The skill allowed a project paragraph for one useful point, but the author used an already-compressed overview to decide that only one point existed. User reports project detail collapsed to one line. Identify useful contributions from full dossier before selecting format; restore native project bullets within verified one-page fit.

## Investigation

The author reduced multiple supported project contributions to a broad
overview, then used that overview as the reason to apply the skill's
single-point paragraph exception. Reviewers saw only the PDF and could not
identify the omitted dossier contributions. The authoring decision must be
made from the full evidence before compression determines its presentation.

## Decision

Identify useful distinct project contributions from the dossier first.
Use native bullets for multiple useful contributions and reserve a paragraph
for a genuinely single useful point. Revisit omitted project evidence during
the existing page-balance pass without adding a bullet quota or relaxing the
one-page and spacing constraints.

## Implementation

Updated the main skill, structure reference and writing guide, and synchronized
their installed copies. Prepared a revised local CV with three native project
bullets covering reusable career records/application tracking, document
editing/templates/live preview/PDF output, and requirement-to-evidence matching.
Tightened the profile and a long experience bullet, and removed a less relevant
research software bullet to retain baseline spacing and one-page fit.

## Verification

Skill validation, focused bundle tests and diff checks passed. The first
expanded local drafts overflowed; the final wording was rendered through the
existing canonical PDF service and verified as one page, then inspected
visually. Source records and the already submitted Aergia draft were not edited.

## Follow-up
