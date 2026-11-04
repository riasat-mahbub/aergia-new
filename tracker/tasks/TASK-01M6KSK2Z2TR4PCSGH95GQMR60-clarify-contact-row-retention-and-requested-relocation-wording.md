---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6KSK2Z2TR4PCSGH95GQMR60
TYPE: task
STATUS: DONE
PRIORITY: null
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- profile
RELATIONS:
  related:
  - BUG-01M6KQABZB737GW6GGZDBJFVG1
AFFECTS:
  files:
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/README.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T17:27:00.322916+00:00'
UPDATED_AT: '2026-11-04T17:27:00.322916+00:00'
---

# Clarify contact-row retention and requested relocation wording

## Background

User clarified that supplied links should remain when they fit readably on one PDF line; remove least-relevant optional links only for wrapping. Location is independent: omit unless matching or requested, and add Open to relocation beside real city/region when disclosure is requested for a different job location.

## Investigation

The prior wording removed links solely for limited role relevance. The user
clarified that relevance should determine removal order only when the
rendered contact row wraps. Location has a separate disclosure rule.

## Decision

Keep supplied links when they fit readably on one PDF line. When they wrap,
remove the least relevant optional links first. Omit a mismatched location
unless requested; if requested for a job in a different location, keep the
real city/region and append Open to relocation. Remote or unspecified job
locations do not establish a mismatch.

## Implementation

Aligned the main skill's authoring and readiness checks, the CV guidelines,
and README. Backend contact-selection mechanics and frozen submission
contracts remain unchanged. Synchronized the installed skill documents.

## Verification

Skill validation, focused bundle tests and diff checks passed. Reviewed the
current guides for contradictory link-removal and relocation instructions.

## Follow-up
