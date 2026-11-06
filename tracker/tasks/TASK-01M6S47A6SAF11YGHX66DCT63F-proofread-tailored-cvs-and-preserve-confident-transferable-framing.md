---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6S47A6SAF11YGHX66DCT63F
TYPE: task
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- skill
RELATIONS:
  related:
  - TASK-01M6H9W8G7S6S39D51579QRRFN
  - TASK-01M66RWY66BMXCB18EYAAEX05F
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/natural-writing.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-06T19:09:01.017257+00:00'
UPDATED_AT: '2026-11-06T19:09:01.017257+00:00'
---

# Proofread tailored CVs and preserve confident transferable framing

## Background

Add a whole-CV proofreading pass to authoring and independent PDF review. Catch spelling, grammar, joined words, repeated phrases, inconsistent claims and unnecessary learning language while retaining reasonable transferable framing and concrete examples. Preserve the existing protocol, frozen evidence, canonical previews and review budgets.

## Investigation

Review of saved application CVs found repeated inherited prose defects,
unnecessarily tentative summaries, and an author workflow focused on layout
without an explicit whole-CV proofreading pass. Existing instructions already
allow reasonable professional inference; proofreading must preserve it.

## Decision

Add a final prose pass within the existing author and preview budgets, with
specific corrections before the final available render. Keep broader,
truthful capability framing and concrete examples, including affirmative
language for established or reasonably inferred strengths.

## Implementation

Updated the main skill to require proofreading before selection and include
it in scannability readiness. Added full-CV proofreading guidance for reused
text, grammar, joined words, duplicate phrases, terminology and contradictions
within the existing bounded factual correction. Independent PDF reviewers now
inspect visible prose and unnecessarily tentative summaries without gaining
dossier access. Synchronized all three instruction files to the installed
skill and verified exact byte equality. Session helpers, schemas and protocol
remain unchanged.

## Verification

- Skill Creator quick validation passed.
- Existing bundle tests passed: `tests/test_tailoring_v10_bundle.py` and
  `tests/test_tailoring.py::test_tailoring_skill_bundle_contains_the_skill_references_and_helper`
  (3 tests).
- Reviewed the diff and ran `git diff --check`.
- Tracker rebuild and validation retain the seven pre-existing fork warnings.

## Follow-up

Apply the updated instructions to future sessions. Existing saved CVs were
reviewed for examples but were not edited by this instruction update.
