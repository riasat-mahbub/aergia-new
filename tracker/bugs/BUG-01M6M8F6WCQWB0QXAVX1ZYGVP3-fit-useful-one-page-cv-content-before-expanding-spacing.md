---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6M8F6WCQWB0QXAVX1ZYGVP3
TYPE: bug
STATUS: PROPOSED
PRIORITY: High
SEVERITY: null
EFFORT: S
OWNER: null
CONFIDENCE: Medium
TAGS:
- tailoring
- skill
- spacing
RELATIONS:
  related:
  - TASK-01M6H9W8G7S6S39D51579QRRFN
  - BUG-01M6H6PMXF7F2HDHWZTQGR4Q08
  - BUG-01M6KVJRC91Y4P3FAR61KN8W5S
AFFECTS:
  files:
  - tailoring-skill/AGENTS.md
  - tailoring-skill/README.md
  - tailoring-skill/skills/aergia-tailor/SKILL.md
  - tailoring-skill/skills/aergia-tailor/references/cv-guidelines.md
  - tailoring-skill/skills/aergia-tailor/references/natural-writing.md
  - tailoring-skill/skills/aergia-tailor/references/independent-review.md
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-04T21:47:01.900396+00:00'
UPDATED_AT: '2026-11-04T21:47:01.900396+00:00'
---

# Fit useful one-page CV content before expanding spacing

## Background

The rewritten skill restores numeric spacing before reconsidering omitted evidence. This encourages sparse one-page drafts and content cuts that preserve whitespace. Prioritize the fullest useful readable one-page candidate, then use remaining space for presentation.

## Investigation

The old balancing sequence explicitly restored normal line height, snug field
gaps and balanced entry gaps before reconsidering useful omitted evidence.
Those values were described as a minimum, below-reference spacing needed an
exception, and overflow advice allowed content cuts without first undoing
optional spacing. The stopping and selection rules rewarded the same order.
The README and subtree guide repeated it, so a local prose fix alone would
leave conflicting instructions.

## Decision

Fit the fullest useful supported content into one readable page first.
Tighten wording and avoidable layout gaps before cutting substantive evidence.
Reconsider omitted details and projects before increasing spacing. Treat the
old restoration target as superseded. Start with supported compact typography
and gaps, inspect actual readability, and use remaining space for presentation.
If extra spacing overflows, undo it before cutting content. Preserve native
bullets, readable body text and truthful evidence.

## Implementation

Changed the main skill's authoring sequence, stopping assessments and candidate
selection advice. Aligned all three references, README and local guide.
An initial offline exercise showed that relabeling the old numbers as
"preferred" still encouraged larger type and wider gaps followed by content
cuts. Removed the restoration target entirely and supplied a concrete compact
starting example (small body, tight line height/field gap, snug entry gap).
The normal font-size token is explicitly larger, not a readability minimum.
Synchronized the installed skill and references. Protocol v10, helper scripts,
hash-bound canonical submission, source ownership, pass/preview budgets and
the final one-page requirement remain intact.

## Verification

Skill validation, all three Node helper test files and three bundle tests pass.
The release smoke check passed again with the final files. Portable and
installed files match, and the official live skill ZIP matches those files.
An initial fresh-agent authoring exercise exposed remaining anchoring on
normal type and preferred gaps; its final two-page result was not accepted.
The revised compact example was verified with the existing canonical renderer:
the same fuller content is two pages at the old spacing and one page with the
new compact example. It retains two projects, 14 native contribution bullets,
both degrees and all supplied contacts on one line. The parent inspected the
actual compact PDF visually. A fresh isolated selection exercise chose the
fuller compact one-page option over the airier one-page draft, identifying the
additional Moodle and Aergia evidence and judging the compact text, links,
hierarchy and subtitles readable. No live CV was submitted by either exercise.

## Follow-up

Existing submitted drafts require a fresh tailoring session for changed CV
bytes; this skill change does not rewrite or accept a saved draft.
