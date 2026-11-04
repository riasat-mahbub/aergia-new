---
SCHEMA: 4
FORMAT: project-tracker
ID: TASK-01M6H9W8G7S6S39D51579QRRFN
TYPE: task
STATUS: DONE
PRIORITY: High
SEVERITY: null
EFFORT: M
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- skill
RELATIONS:
  supersedes:
  - TASK-01M6H8ZYRFTXNX7V3CJ1Q2VFPR
  related:
  - BUG-01M6H6PMXF7F2HDHWZTQGR4Q08
  - TASK-01M3Q8MS3C6J53J2TQAS1FCMV6
AFFECTS:
  files:
  - tailoring-skill/AGENTS.md
  - tailoring-skill/README.md
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/natural-writing.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
LINKS: null
VERIFIED_BY: riasat1998
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-03T18:13:54.823879+00:00'
UPDATED_AT: '2026-11-03T18:13:54.823879+00:00'
---

# Rewrite tailoring authoring around scannability and evidence

## Background

Rewrote the main skill and all three guides around scannability, native bullets, spacing and structure restoration, material review dispositions and precise artifact reporting. Preserved protocol/security/schema contracts and synchronized the installed skill. Four fresh-agent exercises with full frozen capabilities produced native bullets and baseline-spaced one-page PDFs; helper, bundle/protocol, skill validation and release smoke checks passed.

## Investigation

Paragraph-first compression and dominant-style preservation made an earlier
author formatting decision persist across drafts. Restoring numeric spacing
did not trigger reconsideration of paragraph blocks. Existing review findings
could be declined using an inferred compact-layout preference.

## Decision

Use one authoring priority order: truthful relevant evidence, scannable
hierarchy, readable typography and spacing, page preference, then supporting
scanner feedback. Default distinct work contributions to native bullets;
source formatting is editable and compactness is not a paragraph preference.
Restore structure and spacing after compression before reconsidering useful
omitted evidence. Resolve material review findings or explain a concrete
evidence, constraint or explicit-user-preference reason in existing notes.

## Implementation

Rewrote the main skill and all three references; aligned the subtree guide
and README. Added native bullet-list and section-local spacing examples after
an offline exercise exposed guessed bullet glyphs and misplaced style keys.
The guide distinguishes existing-content edits, layout repairs and conditional
new-evidence recommendations using the existing report strings and schema.

Preserved protocol v10, scoped in-memory access, blind ideal-target ordering,
frozen full-history evidence, profile-owned identity, canonical preview/hash
submission, pass/preview budgets, reviewer separation and owner-only decisions.
Helper scripts and public payloads are unchanged. Synchronized the installed
skill and all three references with their portable copies.

## Verification

- Four fresh-agent exercises used synthetic frozen facts, actual renderer
  capabilities and seed manifests. Their revised PDFs were inspected visually.
- Dense paragraph and paragraph-source cases produced native bullet lists;
  the verbose two-page bullet case became one page without flattening distinct
  contributions. All four final PDFs were one page at the spacing baseline.
- The review-response case addressed the existing-content advice while keeping
  undocumented Excel, SQL and Tableau skills out of the candidate.
- Early exercises omitted capabilities; those fixture limitations were corrected
  and the cases were rerun in fresh conversations. Temporary harnesses used the
  existing canonical renderer and did not enter the repository.
- Six bundle/protocol/backend tests and all three Node helper test files passed.
  Final bundle-only checks also passed after adding the wire-format examples.
- Skill validation and reference/example checks passed; independent-review JSON
  examples remained byte-identical. Release smoke passed with an isolated test
  database, including frontend build/typechecking and downloaded bundle checks.
- Installed and portable skill files match. Git diff checks pass. Tracker
  rebuild and validation retain only the seven pre-existing fork warnings.

## Follow-up

Apply the rewritten skill to new sessions. A user-observed pagination mismatch
must be compared with available preview/export evidence before claiming a cause.
