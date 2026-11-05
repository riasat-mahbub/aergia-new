# Scanner module audit

The repeated “Couldn’t evaluate” states have several causes. They are not
explained by stale list metadata alone. The initial database audit found 59
applications, 57 current scanner reports, 36 numeric fit scores and 21 withheld
scores. Six reports had no classified requirements; Scotiabank Cash Management
Specialist had no extracted requirements at all.

The principal remaining limitation is architectural: GLiNER supplies job spans,
but CV matching is a bounded collection of identities, aliases, patterns and
typed constraint evaluators. It is not a general semantic adjudicator. Broad
or unfamiliar responsibilities can therefore remain unevaluable even when the
candidate has relevant transferable experience. An unevaluable requirement is
not evidence that the candidate lacks that qualification.

## Scope and method

Inspected every scanner branch and its composition, plus the shared GLiNER
runtime, application scan/persistence path, freshness and list/detail DTOs,
tailoring evaluation integration and frontend report projection. The review
covered `api/app/scanner/`, the scanner commands and relevant service/routes,
and `web/src/features/applications/domain/scannerReport.ts`.

Captured the actual pinned local model's raw spans for all 59 saved postings
without network access. Replayed the same spans against unchanged linked CVs
before and after the fixes. This separates normalization/matching changes from
model variation, prose edits and PDF layout changes. The 57 linked-CV cases
retain identical job/CV input fingerprints. Private reports, source text and
rollback data are kept outside the repository; regression tests use small
synthetic or public posting excerpts without candidate identity.

## Confirmed defects repaired

| Area | Failure | Repair and controls |
| --- | --- | --- |
| Section classification | Question-prefixed, expanded-contraction, decorated and weighted headings lost candidate context or left importance unknown. Examples include Role Requirements, What you will bring, Basic Qualifications, Technical Skills – 45%, and the bank's long introductory questions. | Normalize decorations and contractions; recognize ordinary qualification/duty introductions, explicit unheaded duties and admission requirements. Unknown employer/toolkit sections remain conservative. |
| Source boundaries | Title-cased or bare skill bullets such as Python were mistaken for headings and disappeared. | List formatting and known skill identities take precedence over the title-case heuristic. Controls cover glyph, indented and plain skill entries. |
| Employer prose | Some accessibility, equal-opportunity, award and recruitment disclosures beneath a qualification heading became candidate gaps. Employer benefits/process heading variants were unrecognized. | Exclude the reproduced disclosures and recognize ordinary employer/process headings independently of the surrounding candidate section. |
| Semantic uncertainty | Short opaque behavioral phrases could become certain Not shown results solely because no matching rule existed. Loose token overlap could also look like evidence for an uninterpreted sentence. | Keep low-confidence opaque behavioral statements unevaluable and discard fuzzy/token-only evidence for unassessable fallbacks. Concrete product identities remain literal checks. |
| Eligibility | Negated/future authorization, authorization for another stated jurisdiction, relocation targets and profile mentions of a desired city could satisfy constraints. Geographic ALL used ANY behavior. | Honor polarity, a supplied jurisdiction, residence context, relocation wording and the location relation. Positive and negative controls cover these independently. |
| Independent keywords | The lexical branch treated “go the extra mile” as Go, could confuse punctuation-bearing language identities, and treated asset management as a preference. | Reuse short-language identity protections, preserve C/C++/C# boundaries and require a contextual preference phrase for asset. |
| Presentation | Unified was reported as actionless; the action inventory did not explicitly cover Match/Organize/Unify. | Recognize these ordinary verbs and the `-ied` inflection, including Unified. No metrics or outcomes are manufactured. |
| Contract limits | A long fallback concept or more than 100 requirements could raise validation errors and abort scanning. | Bound display labels while preserving the full source, expose requirement truncation as partial, withhold a headline score for incomplete extraction and contain extractor validation failures so independent analyses remain available. |
| Frontend projection | A missing semantic evaluation defaulted to Not shown; an unevaluable lexical term could enter the Visible list. | Missing evaluations now remain uncertain; only exact, normalized or variant lexical matches enter Visible. |
| Audit visibility | Numeric min/median/mean/max silently excluded withheld scores, obscuring how many jobs the scanner could not score. | Audit output now explicitly counts numeric/withheld scores, empty/failed extraction and zero classification. |

Contracts, public URLs, database shape, document rendering, CV content and the
70% evidence-evaluability threshold are unchanged. The extractor advances to
v15, matcher and lexical branches to v7, and presentation quality to v4, so old
derived reports are stale rather than silently treated as current.

## Same-input corpus result

| Measure | Before | After |
| --- | ---: | ---: |
| Linked-CV cases replayed | 57 | 57 |
| Numeric fit scores | 36 | 43 |
| Withheld fit scores | 21 | 14 |
| Empty requirement extractions | 1 | 0 |
| Reports with zero classified requirements | 6 | 0 |
| Extracted candidate rows | 919 | 1,195 |

Ten previously withheld reports become scorable: Sobeys, Galant, VTScada,
uOttawa, IXL Learning, Blue Falls Manufacturing, Amazon, Rubicon Path and two
PolicyMe applications. Three previously numeric results are withheld after
the corrected interpretation: the saved CIBC Client Engagement Associate,
Cerebras and Finofo postings. Their earlier percentages depended on incomplete
classification or treating opaque statements as assessable absences. A higher
number of scores is not itself a correctness criterion.

Scotiabank now has 14 extracted rows with 100% classification coverage, rather
than zero requirements. Its evidence-evaluability coverage is 64.3%, below the
unchanged 70% threshold, so the overall percentage remains withheld. Financial
advice, referral/pricing duties and related clauses exceed the current matcher's
interpretation coverage. Adding banking terms to a CV would not repair that
implementation limit.

## Findings that remain limitations

| Area | Finding and practical consequence |
| --- | --- |
| Interpretation | The remaining 14 withheld reports are Scotiabank Cash Management, TD Customer Support, CIBC Client Engagement, Cerebras, Finofo, Citco IT Support, RBC AI Platform, True Sky, Yelp ML, MSI, Motorola, GitLab, Yelp Chat and BDO. Some contain ordinary responsibilities the bounded matcher cannot interpret. This requires a broader, separately validated interpretation design, not lowering the confidence gate or inventing CV claims. |
| Boilerplate/layout generalization | The repaired disclosures are not a universal posting parser. Salary, employer narrative, informal nested headings and recruitment text can still leak into candidate sections in some saved postings. Future coverage must test admission and exclusion together. |
| Typed constraints | The extractor does not generally populate authorization jurisdiction/sponsorship, enforce arbitrary numeric thresholds such as internet speed, or use all duration `allowed_evidence_sources` metadata. The matcher now honors supplied jurisdiction/location relations, but this does not make every eligibility condition inferable. |
| Score semantics | Classification coverage and evidence evaluability are separate. Low classification currently warns rather than independently gating a numeric score. PARTIAL leaf projection is coarse; it does not express every unknown constraint dimension. These existing score-policy choices were audited and left unchanged. |
| CV scope | Matching assesses the submitted/current CV, not the entire Library. A missing CV example is not a finding about all candidate history. |
| PDF and ATS | PDF recovery and ATS guidance are independent of semantic Job Fit. Initially 39 reports had PDF warnings, chiefly visible link-label/address checks (36/18), with reading-order/date/parser findings on smaller subsets. These warnings do not cause the withheld fit score. The PDF worker is bounded by time, memory, pages, output and concurrency; recovery expectations use the canonical renderer. No new PDF defect was reproduced requiring a renderer change. |
| Frozen tailoring | Existing tailoring snapshots and preview evaluations remain frozen. They are not backfilled or reinterpreted in place. New tailoring sessions use the corrected scanner versions. |

## Verification and refresh

Final backend suite: **1,189 passed, one skipped**. Frontend scanner projection
tests, lint, typecheck, architecture fixtures/checks and generated-schema check
passed. The tailoring helper tests and release smoke gate passed. Ruff and
diff checks passed. Existing dependency deprecations, the unrelated
RichTextToolbar hook warning, generated-route lint notice and documented
tracker fork warnings remain.

The new audit regression file covers posting layouts, exclusions, literal
identity controls, uncertainty, eligibility polarity/location relations,
positive eligibility evidence, long input, truncation and branch failure
isolation. An earlier pre-fix run reproduced 29 failing cases; six additional
eligibility cases and two contract-limit cases were separately reproduced
before their repairs.

The canonical-renderer backfill refreshed **57 reports with zero failures**.
Two applications have no usable linked CV. The resulting database audit agrees
with the replay: 43 numeric scores, 14 withheld, zero empty extractions, zero
failed extractions and zero reports with zero classification. All 57 results
are current for their inputs and versions.

Read-only calls through the actual list/detail DTO-building paths compared all
59 applications: scanner summaries and statuses agree. SHA-256 comparisons
confirmed unchanged inputs for all 59 applications, all 168 CV records, five
Libraries and 21 Library entries, three templates, all profile data and 99
frozen tailoring sessions. Only derived scanner reports and their application
update metadata were refreshed. A protected reversible snapshot of the prior
scanner fields is retained under `/tmp/aergia-scanner-module-audit/`.

Further interpretation work is tracked by
`TASK-01M6PCPTMAPTKFB2N2H21ZATW2`. It should use source-grounded decomposition
of ordinary responsibilities, entry-local CV evidence and explicit unknown
states, while retaining deterministic typed constraints, logical aggregation
and scoring. Validation must include banking, support and software postings,
absent qualifications, negated/future claims, compound duties and employer
disclosures. Adding more isolated aliases or reducing the gate alone will not
provide reliable general coverage.
