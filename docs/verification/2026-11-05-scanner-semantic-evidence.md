# Scanner interpretation and semantic evidence

This follow-up implements source ranges on atomic requirements, additional
typed-constraint handling, explicit uncertainty reasons, a synthetic evaluation
corpus, and two local semantic-evidence adapters. It builds on the separate
[scanner module audit](2026-11-05-scanner-module-audit.md).

## Behavior and boundaries

The deterministic matcher, typed constraints, logical aggregation, and score
policy remain the official analysis. The extractor normalizer is versioned
independently from the underlying pinned GLiNER artifact. Old reports become
stale when their interpretation or matcher version changes. Existing tailoring
sessions are never rewritten: their frozen scanner identity is checked by the
existing stale-context guard.

`uncertainty_reason` and plain-language `uncertainty_detail` are optional on
semantic analysis, requirements, and expression evaluations. Reasons distinguish
an uninterpreted requirement, ambiguous evidence, unconfirmed eligibility,
processing failure, and a processing limit. Missing authorization or location
does not assert ineligibility. The frontend keeps uncertain results separate
from an assessed absence of evidence and displays whole-analysis failures even
when extraction produced no rows.

Evidence budgets now withhold the headline fit score instead of scoring against
citations silently omitted from the report. Existing supported rows remain
reviewable. Parent expressions can retain references to the complete bounded
evidence set.

## Local semantic experiments

`SCANNER_SEMANTIC_MODE=off` is the default. `shadow` adds an optional diagnostic
`semantic_shadow` branch. It cannot change the official semantic branch,
keywords, scores, constraints, CV content, or rendering. There is deliberately
no setting that promotes model judgments into score credit.

Both adapters assess an individual CV field or bounded sentence and return
exact original quotations with entry and field provenance. Invented, missing,
or mismatched quotations cannot establish support. Conflicting positive and
negative model evidence causes abstention. Typed constraints are left to the
deterministic evaluator. Retrieval, tokens, leaf count, inference calls, and
the cache are bounded; unknown or skipped coverage is exposed. A deadline is
checked between calls; an in-flight call may finish after that deadline.

The NLI adapter loads Transformers artifacts with `local_files_only=True` and
`trust_remote_code=False`. It requires an immutable revision, checks the
artifact's entailment/contradiction/neutral label map, and abstains rather than
truncating an oversized pair. The initial evaluation artifact is
`cross-encoder/nli-deberta-v3-small` at
`fa2804872c3b4bd748f38c0185cc85775361e735`; the default probability threshold is
0.9. This is a pilot choice, not a validated production scoring model.

The structured adapter accepts an HTTP origin on a numeric loopback address
only, disables proxies and redirects, and verifies the installed Ollama model
digest before and after each request. Cloud model names are rejected. No model
is pulled automatically. Its output uses a closed JSON schema and exact-quote
validation. The model/runtime must be installed and warmed separately; an
unavailable model produces a failed diagnostic rather than a scored penalty.

The bounded process-memory cache is keyed by policy, model/revision/settings,
the complete requirement interpretation, flattened CV fields and inference
budget. It stores no disk copies of CV evidence; failures and deadline-limited
runs are retried. Disabling or changing shadow configuration changes its
version identity, including frozen-session compatibility.

Available environment settings:

| Setting | Default |
| --- | --- |
| `SCANNER_SEMANTIC_MODE` | `off` (`shadow` opts in) |
| `SCANNER_SEMANTIC_BACKEND` | `nli` (`local_json` also available) |
| `SCANNER_NLI_MODEL` | `cross-encoder/nli-deberta-v3-small` |
| `SCANNER_NLI_REVISION` | immutable revision above |
| `SCANNER_NLI_THRESHOLD` | `0.9` |
| `SCANNER_LOCAL_JSON_ENDPOINT` | `http://127.0.0.1:11434` |
| `SCANNER_LOCAL_JSON_MODEL` | empty; set an installed model name |
| `SCANNER_LOCAL_JSON_DIGEST` | empty; set the installed SHA-256 digest |
| `SCANNER_SEMANTIC_TIMEOUT_SECONDS` | `10` per local HTTP operation |

## Evaluation policy

The checked-in corpus is synthetic and contains no copied private CV history,
identity, credentials, or full saved postings. It covers banking, support and
software/AI themes from the unresolved-report audit, with positive evidence,
partial compound duties, missing qualifications, negation, future intent,
eligibility unknowns, and employer prose controls. Labels are engineering
annotations, not an independent human validation study.

Reports include status confusion, support precision, false credit, abstention,
provenance and latency, with sector and split breakdowns. A small synthetic
held-out subset is a regression control, not sufficient evidence of general
production accuracy. Semantic scoring requires a separate promotion decision
after independent annotation, adequate held-out coverage, reliable negative
controls and measured operational performance. More scored jobs alone is not
the success criterion.

## Measured result

The 14-case corpus has 43 criteria, 15 employer-prose exclusions, eight
development cases and six synthetic held-out cases. Its canonical hash is
`ad36ce6c32cf626432eeaa72424245328a0cb7ce6e0c82ab845b94269c8ec8c4`.
The rule-path baseline runs the real normalizer and matcher without learned
GLiNER spans; model adapters assess the annotated hypothesis directly. This
exposes component and interpretation limits, rather than claiming a complete
extraction-model evaluation.

| Assessor | Exact status | Support precision | False support | Abstention |
| --- | ---: | ---: | ---: | ---: |
| Deterministic rule path | 41.9% | 100% (2/2) | 0 | 39.5% |
| DeBERTa NLI, threshold 0.9 | 32.6% | 50% (1/2) | 1 | 20.9% |
| Qwen 2.5 0.5B structured JSON | 11.6% | 0% (0/4) | 4 | 65.1% |

Qwen's installed Ollama digest was
`a8b0c51577010a279d933d14c2a8ab4b268079d44c5c8830c0a93900f1827c67`.
This very small LLM is an integration pilot, not representative of every local
LLM. Both model candidates failed the false-support control, so scoring stays
deterministic and semantic inference stays disabled by default. Even the
rule-path precision is based on only two positive predictions. All emitted
benchmark citations had valid source locations, illustrating why provenance
alone does not establish entailment. Full aggregate outputs are retained under
`/tmp/aergia-semantic-benchmark-*.json`; they contain no CV or job prose.

The benchmark caught a real error: a Kafka tool match in a sandbox could earn
credit for production operation. Production qualifiers now require contextual
evidence instead of ordinary tool-identity credit. Compound target clauses are
retained, and raw syntax-only duty clauses remain uncertain until their
meaning can be assessed reliably. Familiar normalized concepts retain their
existing evaluators; shared-object verbs and subordinate QA methods are not
manufactured as separate obligations.

Typed conditions now extract stated authorization jurisdiction/sponsorship,
residence alternatives and bandwidth thresholds. Bandwidth evaluation requires
an explicit candidate connection fact, the correct unit/direction and a
consistent observation; projects, courses, future plans, negation and byte/bit
ambiguity do not establish a home connection. Duration matching enforces
allowed source categories, permits explicitly accepted dated projects, merges
overlaps, and does not count future time. Unknown constraints stay unknown.

Replaying all 57 saved linked-CV jobs against their unchanged raw GLiNER spans
and unchanged CVs produced **35 numeric scores and 22 withheld scores**, with
zero empty/failed extractions. All 57 job/CV fingerprints match the earlier
audit. The preceding audit had 43 numeric scores: eight become withheld when
previous certain gaps are correctly treated as unresolved duties or
unconfirmed conditions. This is a conservative correctness change, not a
coverage improvement claim. No scoring threshold was lowered. General banking
and support interpretation remains an open accuracy problem, tracked by
`TASK-01M6PT2G8WC6VTNYS87YP9KE2B` before any model promotion.

## Verification and refresh

The full backend suite passed **1,241 tests, one skipped**. A subsequent
conditional-sponsorship edge fix passed the focused 111-test scanner set.
Frontend projection tests, lint, typecheck, architecture checks/fixtures,
generated-schema checks and tailoring helper tests passed. The final release
smoke gate passed with the canonical Chromium renderer. Ruff and diff checks
passed. The existing frontend hook warning, dependency deprecations and seven
documented tracker fork warnings remain.

The real canonical-renderer backfill refreshed **57 reports with zero
failures**. The audit confirms 57 current reports, zero stale reports, 35
numeric scores, 22 withheld scores, and zero empty/failed extractions or
zero-classification reports. Two applications have no usable linked CV.

SHA-256 guards confirmed unchanged inputs for all 59 applications, 168 CV
records, five Libraries and 21 Library entries, three templates, 23 profiles
and 99 frozen tailoring sessions. Only derived scanner fields and application
update metadata were refreshed. A private reversible snapshot and aggregate
results are retained in `/tmp/aergia-scanner-semantic-refresh/`.
