# Graduate-posting scanner repair

The Bell application was inconclusive because the scanner lost requirement
structure. This was an extraction failure, not a finding that the candidate
lacked sufficient evidence to apply.

## Causes and changes

- `Education & Eligibility` and `Core Capabilities & Technical Skills` were
  unknown headings. Most qualification bullets disappeared and admitted ones
  had unknown importance, leaving the qualification scoring bucket empty.
  These and other common compound/required headings now classify correctly.
- Graduate-program growth/networking promises entered the responsibility
  bucket. Program benefits and application-process text are now excluded.
  “What's in it for you?” also identifies employer benefits across postings.
- EDA, predictive modelling and ETL/data modelling were missing reusable
  concepts. Compound duties now retain them, and pipeline scalability stays
  an independent obligation rather than being inferred from ETL alone.
- Degree/diploma alternatives share their listed fields and use the minimum
  acceptable level only for an explicit alternative list. Diploma evidence
  retains entry-local provenance; an unrelated field still cannot satisfy it.
- A closed parenthetical example list followed by `or`/`and` now gives that
  connector its own scope. Familiarity with Agile can satisfy the explicit
  alternative to Jira/Confluence/Miro; those products remain distinct.
- Visualization tools remain an obligation alongside communicating findings.
  General communication alone does not establish visualization-tool use.
- Long unparsed build/deploy/scale fallback sentences remain unverifiable
  without invented CV evidence rather than becoming unjustified Not shown.

No weights, scoring thresholds, public schemas, database shape or CV content
were changed. Extractor normalization advances to `gliner2.5-structured-v13`
and matcher behavior to `job-fit-v5`. Existing frozen tailoring contexts
retain their snapshots and require a new session when stale.

## Unchanged-CV comparison

| Measure | Stored result before repair | Repaired dry run |
| --- | --- | --- |
| Extracted candidate rows | 12 | 19 |
| Qualification rows scored | 0 | 13 |
| Classified coverage | 75% | 100% |
| Evidence scoring coverage | 66.7% | 81.1% |
| Job-fit availability | Inconclusive | Available |

The percentage is a visibility assessment, not an application eligibility
verdict. Newly recognized requirements include the professional-experience
limit; the scan identifies a possible conflict with the listed history.
Relocation willingness, general program eligibility and some broad behavioral
claims still need confirmation or more concrete evidence. Production MLOps,
cloud deployment and visualization tooling are not inferred from adjacent work.

## Validation

Regression tests replay the cached pinned model's 32 captured spans for the
public posting, alongside rules-only extraction and synthetic CV snippets.
No candidate identity or private dossier is committed. The first 13 cases
failed before the fix. Final focused checks passed 231 tests, including
existing cross-job extraction/matching/scoring regressions and the added
negative controls. Ruff and diff checks passed.

The release smoke gate passed. A full rendered rescan of the selected
application succeeded with all writes rolled back and detected the expected
extractor/matcher staleness. The full backend suite passed **1,087 tests,
one skipped**. The final scanner suite passed **351 tests**, including the
last heading and uncertainty regressions. Existing dependency warnings remain.

The selected Bell application's saved scanner result was then refreshed:
one application scanned, zero failures. Its stored result is available with
81.1% evidence coverage, 13 scored qualifications and four explicitly
unverifiable requirements. The linked CV ID, revision and content fingerprint
were verified unchanged. No other application was rescanned.
