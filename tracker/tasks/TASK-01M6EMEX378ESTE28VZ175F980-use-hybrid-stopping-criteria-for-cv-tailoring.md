---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6EMEX378ESTE28VZ175F980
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
  - TASK-01M6EM53Z6CNTSVMFMZNN87YHA
  - TASK-01M675HWHZE6BJ5PD708H1K3VF
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/AGENTS.md
  - tailoring-skill/README.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-02T17:21:08.200078+00:00'
UPDATED_AT: '2026-11-02T17:21:08.200078+00:00'
---

# Use hybrid stopping criteria for CV tailoring

## Background

Require two to five author review passes with explicit quality conditions after the minimum, retain the five-successful-preview ceiling, and request independent review after content and layout checks.

## Investigation

The helper and backend already cap successful previews at five. The authoring
instructions had no explicit minimum review count or combined stopping rule,
and allowed independent review before content and layout had settled.

## Decision

Require two author review passes, emphasizing content/job fit and then visual
readability. Stop after that minimum when explicit quality conditions hold;
continue useful revisions up to five author passes or five successful previews.
Review passes can inspect the same canonical PDF without consuming a render.
Keep the existing independent-review limit and request it after author checks.

## Implementation

Updated portable and installed skill instructions and CV guidelines, with
matching subtree documentation. The quality conditions cover truthful visible
evidence, spacing/hierarchy/page balance, contact-row fit, PDF recovery and
remaining meaningful improvements. At a maximum, choose the most accurate,
readable saved attempt and disclose material unresolved issues. Helper,
backend, protocol and existing drafts are unchanged.

## Verification

Both portable and installed skills pass `quick_validate.py`. `cmp` confirms
the two installed files match their repository copies. `git diff --check`
passes. Tracker rebuild and validation complete with zero errors and the
seven existing fork warnings. Runtime tests are not needed for this
guidance-only change.

## Follow-up

Apply the hybrid rule during subsequent tailoring sessions.
