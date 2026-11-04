# Aergia tailoring skill

This directory contains a self-contained skill for installed coding agents
such as Codex, Claude Code, and OpenCode. Install or copy
`skills/aergia-tailor/` into the agent's user-level skills directory. The
browser entrypoint remains `/agent/tailor/$sessionId`.

The protocol v10 helper exchanges the URL-bound one-time code for a scoped,
in-memory capability. It first exposes only the whitelisted job object so the
agent can write a complete fictional `output/ideal-target.md`. After that
blind stage, it exposes the frozen dossier, including the profile, Library
history, and any readable source CV. The source CV is supplementary evidence
and is not exposed before the ideal target is complete.

The agent writes a complete candidate, previews it through Aergia's canonical
renderer and scanner, and completes two to five author review passes using
the skill's quality conditions to decide when to stop after the minimum.
For this user's CVs, the selected canonical PDF stays one page unless the user
explicitly asks for more. Within that constraint, the author prioritizes
truthful relevant evidence, scannable structure, readable spacing, and scanner
feedback as supporting evidence. Fit the fullest useful evidence in a compact,
readable one-page layout before increasing spacing. Tighten wording and
avoidable gaps before cutting substantive content, and reconsider useful
omitted details and projects before using leftover room for whitespace. The
skill provides a compact starting layout with no spacing-restoration target.
If extra spacing creates page two, undo that spacing first; verify every
changed candidate through a new preview. Retain supplied links when the
contact row fits readably on one line; if it wraps, remove the least relevant
optional links first. Omit mismatched location unless requested; when requested
for a job in a different location, show the real city/region with “Open to
relocation”. Give every included project a short, factual, job-relevant
subtitle. Distinct experience contributions start as concise bullets. The
passes assess these dimensions separately and can inspect the same preview
when no useful edit is needed.
Each preview freezes the server's canonical candidate and exact PDF. Up to
five successful previews
are available; submission explicitly selects one by
evaluation ID and candidate hash. The user's explicit preferences guide the
final choice within the one-page requirement for this user's CVs.

For the advisory fit review, the helper exports the selected PDF,
`job.json` with only the company, role, and description, and a binding
manifest. A fresh host-delegated reviewer inspects that package using
`skills/aergia-tailor/references/independent-review.md`. The report is bound
to the selected PDF and does not gate submission. When delegation or PDF
inspection is unavailable, the agent records that limitation honestly. The
author requests one initial review after the content and layout checks and
may request one follow-up after a consequential revision within the remaining
author-pass and preview budgets. The author resolves material findings or
records a concrete reason for declining them in the existing review notes;
requests needing additional factual evidence remain conditional. An explicit
user instruction can skip the review; a missing report remains visibly
“Not run.”

The server owns validation, candidate normalization, rendering, scanner
findings, and submission binding. A successful submission creates an
unlinked draft for the authenticated user to review; it does not replace the
application's current CV. Never request a normal Aergia access or refresh
token, persist the scoped capability, or edit source CV and Library records.
