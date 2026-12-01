# Repair job-fit extraction and evidence matching

Status: implemented and verified on `fix/job-fit-evidence-matching`.
Root bug: `BUG-01M66SN72BF8QB5D3SSDJBSP6N`.

## Execution checkpoint

All delegated workers use `gpt-6-luna` at `max` reasoning. Extraction and
taxonomy, contextual matching, and aggregation/scoring have disjoint owners;
the coordinator owns anonymized fixtures, integration, freshness, report
explanations and release verification.

- P01 baseline reproduced seven failing cross-layer judgments before changes.
- Captured the cached pinned extraction model offline once: long-document path,
  23 spans. Ordinary tests replay these spans without model/network access.
- Frozen-context upgrade tests pass: extractor or matcher changes reject
  continued authoring while leaving the old snapshot/hash intact.
- Frontend report tests distinguish unevaluable components from genuinely
  missing evidence; lint/type/architecture/codegen checks pass with the
  existing unrelated RichTextToolbar warning.
- The aggregation audit found a separate ANY coverage defect. Its correction
  requires scoring version v5, with existing weights unchanged.

Final integrated results and targeted rescan instructions are recorded in
[the completion report](../verification/2026-10-30-job-fit-repair-completion.md).
The full backend suite passed (1,067 tests, one skipped); final reviewer
edge-case fixes passed the 107-test matching/integration suite. The release
smoke gate passed. No scan result was persisted by the repair's dry runs.

## Outcome

Make job-fit results reflect the meaning of requirements and the evidence
already visible in a CV. Ordinary paraphrases must not need copied job text
or particular action verbs to receive credit. Missing evidence, partial
coverage and an extraction/matching failure must remain distinguishable.

The ZS case is a regression example, not the specification for a ZS-specific
matcher. Success is correct individual judgments and explanations across
several job/CV pairs, not a chosen score for this candidate.

## Confirmed causes

- Seven of 25 requirements fell back to long sentence-shaped concepts.
  SDLC and requirements translation consequently depended on near-verbatim
  matches instead of identifiable concepts and responsibilities.
- Sentence splitting treated abbreviations as sentence ends: `e.g.` split
  LoRA/QLoRA from their parent, and `esp.` separated Unity Catalog from
  Databricks. This also distorted counts and list semantics.
- Generic `AI` was promoted to `AI-assisted development`, replacing the
  meaning of governance and prompt/response-guardrail requirements.
- `communication skills` was classified as an unknown technical product and
  routed into literal skill matching instead of behavioral evidence matching.
- Prior experience matching required an action verb from a small list in the
  exact sentence containing the concept. `Translated … using Agile` received
  less credit than `Delivered … using Agile`.
- Degree constraints passed, but degree/field concept matching still failed.
  Some evidence bundles also attached a master's-degree observation to a
  bachelor's-degree location rather than retaining entry-local provenance.
- Conservative aggregation combined these upstream failures into misleading
  Partial/Not shown results. Some fallback expectations cannot reach Supported
  even when the job phrase is copied verbatim.

## Scope and decisions

Keep the public URLs, database shape and scanner wire contract unchanged.
Use the existing structured expressions, evidence dimensions, provenance,
`unverifiable` status and scoring-coverage diagnostics. The UI already labels
`unverifiable` as “Couldn’t evaluate.”

Improve the existing extractor and matcher first. No new model provider,
automatic CV rewriting, broad rescan on page load, global threshold lowering,
or blanket credit for keyword presence. Extend shared concept normalization
with reusable concepts, not entire posting sentences or candidate-specific
exceptions. Existing PDF and lexical analysis remain independent.

Allow Not shown only when an intelligible requirement was actually evaluated
without supporting CV evidence. Extraction uncertainty alone must not become
an apparent candidate deficiency. Preserve genuine absent requirements and
explicit contradictions.

## Work packages

### P01 — Freeze reproductions and expected judgments

Create an anonymized fixture under `api/tests/fixtures/scanner/` containing
the job, a representative CV, captured model spans or extraction output,
and human-readable expected requirement/component judgments. Recompute
offsets after anonymization. Do not commit session codes, capabilities,
personal contact details or the full private dossier.

Add failing regression cases before changing production behavior. Include
wording variants and negative controls, and retain the existing AlayaCare,
Convverge and audit fixtures as cross-job checks. Separate extraction errors
from matching errors by testing both captured extraction and corrected
structured requirements against the same CV.

Deliverable: a reproducible baseline showing the specific failures, expected
evidence excerpts and component-level reasons, without network/model calls
in the ordinary test suite.

### P02 — Repair requirement extraction and normalization

Primary files: `api/app/scanner/extraction.py`,
`api/app/services/relevance_taxonomy.py`, and existing skill normalization
where appropriate.

- Preserve bullet boundaries, parentheses, abbreviations and decimal/version
  punctuation. Keep attached examples and modifiers in their source scope.
  Test original text and offsets, not merely the number of extracted rows.
- Represent responsibilities as identifiable concepts plus expectations.
  Normalize lifecycle/SDLC, requirements translation, communication and
  data-driven decision making across ordinary phrasing. Preserve qualifiers
  such as product outcomes, ownership and scale as actual dimensions rather
  than silently dropping them.
- Preserve named technologies as separate identities. Parse subject/example,
  conjunction and alternative relationships from the wording. “Patterns like”
  must not automatically turn every illustrative method into a mandatory
  checklist; equally, one method name must not prove all delivery duties.
- Remove the bare `AI` → coding-assistance substitution. Keep responsible AI,
  governance, guardrails, model integration and coding assistance distinct.
- Normalize degree level and field alternatives structurally, including
  equivalent-experience alternatives where the posting permits them.
- Preserve poorly understood requirements and source provenance, but flag
  extraction uncertainty using existing warning/confidence facilities.
  Do not silently drop difficult requirements or treat fallback sentences
  as trustworthy exact-match concepts.

Deliverable: readable, source-grounded requirement trees for the fixture and
cross-job examples. RAG/LoRA and Databricks/Unity Catalog remain attached to
the correct requirements; unrelated AI topics do not collapse together.

### P03 — Match evidence meaning and context

Primary files: `api/app/scanner/matching.py` and shared concept normalization.

- Route behavioral and professional-practice concepts through their own
  normalized evidence matching, not unknown-product identity matching.
- Recognize ordinary paraphrases such as communicating technical findings,
  translating client needs into software, and working through SDLC stages.
  Keep concept support, responsibility/expectation support and constraints
  separately explainable.
- Replace the brittle verb gate with clause/entry-aware evidence assessment.
  Extend action recognition and sentence handling, but do not allow an
  arbitrary action elsewhere in a role to prove an unrelated capability.
  Preserve negation, future intent and skills-only evidence distinctions.
- Match degree level and field together within the relevant education entry.
  A supported structured degree must not be defeated by differences such as
  “Bachelor's degree” versus “Bachelor of Computer Science and Engineering.”
  Attach observations to the locations that actually establish them.
- Resolve meaningful fallback expectations where context supports them;
  mark genuinely unassessable fallbacks unverifiable instead of permanently
  capping copied text at Partial or emitting an unjustified Not shown.
- Keep evidence entry-local unless a requirement explicitly permits combining
  entries, such as non-overlapping experience-duration calculations.

Deliverable: a requirement can be traced to the precise CV text and reasoning
that produced its status. Equivalent wording produces equivalent results.

### P04 — Verify aggregation, uncertainty and explanations

Primary files: `api/app/scanner/aggregation.py`,
`api/app/scanner/scoring.py`, `api/app/scanner/results.py` as needed.

- Audit All/Any/Examples aggregation with corrected extraction and evidence.
  Keep actual missing mandatory components Partial/Not shown; preserve
  alternatives and illustrative examples without inflating coverage.
- Separate extraction/matching uncertainty from evidence absence. Reuse
  unverifiable and existing scorable-fraction/insufficient-evidence behavior.
  Inspect the denominator as well as the score so removing uncertain rows
  cannot produce a misleading apparent improvement.
- Ensure component counts, missing-component explanations, excerpts and
  requirement-level labels agree. A passing degree constraint must not be
  presented as zero recognized degree components after normalization.
- Confirm existing application and tailoring report consumers display these
  statuses accurately. Change frontend domain explanations only if tests
  reveal a mismatch; read `web/AGENTS.md` before touching that subtree.

Do not change scoring weights or tune thresholds to reach a desired ZS
percentage. Change scoring behavior only if a separate demonstrated defect
requires it, with explicit regression evidence.

### P05 — Versions, freshness and safe recalculation

Primary files: `api/app/scanner/service.py`,
`api/app/scanner/freshness.py`, `api/app/commands/scanner_backfill.py`,
and tailoring context/version tests.

- Bump extractor and matcher behavior versions. Bump semantic scoring or
  result-schema versions only if those semantics/contracts actually change.
- Test that old application results become stale and fresh extraction is
  used when recalculating. Rerunning only the matcher against the broken
  frozen extraction is insufficient.
- Leave historical tailoring contexts, previews, hashes and review bindings
  immutable. Existing sessions must follow the stale-context contract;
  fresh tailoring sessions use the new extraction/version set.
- Prepare a scoped dry run for the affected application using the existing
  scanner-backfill command. Compare old/new requirement trees, statuses,
  provenance and scorable coverage. Applying it to live application state is
  a separate, explicit rollout action after implementation validation.
- Do not automatically rescan every application or rewrite saved CVs.

Deliverable: reproducible before/after report and a targeted rescan procedure,
with existing history and unrelated application data preserved.

### P06 — Release verification and cutover

Run focused tests during P02–P05. Once integrated, run the backend suite,
frontend report checks, tailoring helper tests and release smoke gate. Run
one bounded real-model extraction check against the representative posting
to confirm that model-span handling and deterministic normalization compose
correctly; record model/revision and any unavailable runtime coverage.

Review cross-job regressions before marking complete. Save the final report
under `docs/`, update the tracker, and run `tracker rebuild && tracker validate`.
If delivered on a feature branch, merge into `master` with a regular merge
commit as the repository requires; do not merge or deploy merely because
the plan has been approved.

## Acceptance matrix

| Case | Expected behavior |
| --- | --- |
| Explicit business-to-software requirements translation | Recognized without copying the job sentence; evidence attached to the actual delivery entry. |
| SDLC with implementation, tests and deployment | Recognize those stages consistently across both lifecycle requirements; retain any genuinely missing requested stage as partial coverage. |
| Communicating technical findings to several disciplines | Recognize communication capability without requiring the literal phrase “communication skills.” |
| Agile/Scrum client delivery | Stable coverage across equivalent verbs and syntax; negated or future-only experience does not become demonstrated experience. |
| CS bachelor's plus CS master's | Recognize compatible level and field, with correct institution/entry evidence. An unrelated degree fails the field requirement. |
| RAG pipeline with hybrid retrieval | Recognize the demonstrated pipeline/method components; absent fine-tuning, deployment or evaluation details remain absent where required. |
| Responsible AI, governance and guardrails | Coding-agent use alone does not satisfy these requirements. |
| Missing AWS/Azure, Kubernetes, LoRA or user-scale evidence | Remains missing; Docker does not imply Kubernetes and corpus size does not imply production user count. |
| Unknown extraction or malformed fallback | Visible evaluation uncertainty, not a definitive statement that the candidate lacks evidence. |
| Repeated extraction/rescan | Stable trees and scores for identical versioned inputs; stale results and frozen tailoring contexts behave correctly. |

Also test abbreviations (`e.g.`, `i.e.`, `esp.`, `etc.`), parentheses,
multi-line bullets, conjunctions, alternatives, degree field lists, adjacent
sentences, negation and future intent. Include at least one held-out job/CV
pair beyond the existing fixtures to check that the repair generalizes.

## Verification commands

```bash
cd api
.venv/bin/pytest -q tests/test_scanner_extraction.py tests/test_scanner_matching.py tests/test_scanner_scoring.py tests/test_scanner_backfill.py tests/test_scanner_audit.py
.venv/bin/pytest -q tests/test_tailoring_v10_context.py tests/test_tailoring_v10_lifecycle.py tests/test_tailoring_evaluation.py
.venv/bin/pytest
cd ../web
npm run test:scanner-report
npm run lint && npm run typecheck
npm run architecture:test && npm run architecture:check && npm run codegen:check
cd ..
node --test tailoring-skill/tests/*.test.mjs
./dev.sh --smoke
tracker rebuild && tracker validate
```

Run code generation only if a canonical document-model change becomes
necessary; generated files remain generated. No such change is currently
planned. Existing documented tracker fork warnings are not part of this fix.

## Execution order

P01 → P02 → P03 → P04 → P05 → P06. Matching tests may be developed alongside
extraction tests, but freeze the normalized extraction contract before final
matcher integration. Review the requirement/evidence diff at each boundary
instead of using aggregate score movement as the acceptance gate.
