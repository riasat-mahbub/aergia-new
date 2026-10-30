---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M66SN72BF8QB5D3SSDJBSP6N
TYPE: bug
STATUS: PROPOSED
PRIORITY: High
SEVERITY: null
EFFORT: null
OWNER: null
CONFIDENCE: Medium
TAGS: null
RELATIONS: null
AFFECTS:
  files:
  - api/app/scanner/extraction.py
  - api/app/scanner/matching.py
  - api/app/scanner/aggregation.py
  - api/app/services/relevance_taxonomy.py
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-10-30T16:18:02.443538+00:00'
UPDATED_AT: '2026-10-30T16:18:02.443538+00:00'
---

# Job-fit extraction and matching miss explicit CV evidence

## Background

Reproduced on the submitted ZS CV: explicit business-requirements translation and SDLC are Not shown; communication skills require literal phrasing; Agile becomes Supported after substituting a recognized verb. Seven of 25 requirements fell back to whole-sentence concepts. Generic AI is misclassified as AI-assisted development in governance/guardrail requirements. Degree constraints pass while degree concepts fail. Sentence splitting breaks e.g. and esp. into misleading fragments.

## Investigation

Inspected selected ZS preview 5Jx8GurN5o7XZ3StJttCopdeVUyTei-6 and
reproduced its semantic results with evaluate_semantic_coverage against the
canonical candidate and frozen extraction. Seven of 25 requirements use
whole-sentence concepts with confidence 0.38. Sentence regex splits e.g.
and esp.; the generic AI alias turns governance and responsible-AI guardrails
into coding-assistance concepts. Degree constraints pass while unnormalized
degree and field-list concepts fail.

In-memory counterfactuals: literal communication skills changes Not shown to
Supported; replacing the Agile-bearing sentence's unrecognized Translated
with Delivered changes Partial to Supported. Copying the requirements-translation
job phrase reaches only Partial because its expectation is OTHER. A separate
SDLC requirement is Supported while the whole-phrase SDLC requirement is Not
shown. Complete PDF recovery rules out missing rendered text as the cause.

## Decision

Repair extraction and matching with paraphrase and negative-control
regressions. Do not rewrite CVs to copy malformed requirement text or infer
unsupported named platforms. Preserve frozen sessions; use new extraction
and rescanning after a fix.

## Implementation


## Verification

Read-only reproduction completed; no scanner logic or stored CV changed.
Detailed diagnostic report and temporary reproduction script were produced
under /tmp. This entry tracks the unresolved implementation work.

## Follow-up
