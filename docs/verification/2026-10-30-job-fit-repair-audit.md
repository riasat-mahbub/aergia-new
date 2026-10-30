# Job-fit repair: anonymized before/after audit

Generated from the unchanged anonymized CV and public posting. Baseline is
the recorded pre-fix result; repaired analysis replays actual cached-model
spans through the new extractor and matcher. No CV wording was changed.

- Extractor: `fastino/gliner2.5-small-v1@cab1bddfd30fda7b803a4691c41f90378a2d517a+gliner2.5-structured-v12`
- Matcher: `job-fit-v4`
- Semantic scoring: `job-fit-v5`
- Model inference: offline, long path, 23 captured spans.

| Requirement | Baseline | Repaired |
| --- | --- | --- |
| Architecture | partial | partial |
| Requirements translation | not_evidenced | supported |
| Technical execution | not_evidenced | partial |
| Data-driven decisions | not_evidenced | partial |
| LLM pipelines | not_evidenced | partial |
| SDLC duties | supported | supported |
| Databricks/governance | not_evidenced | not_evidenced |
| Responsible-AI guardrails | partial | not_evidenced |
| DevOps | partial | partial |
| Education | partial | supported |
| Cloud platforms | not_evidenced | not_evidenced |
| Infrastructure as code | not_evidenced | not_evidenced |
| Communication | not_evidenced | supported |
| SDLC practice | not_evidenced | supported |
| Agile | partial | supported |

## Coverage diagnostics

| Diagnostic | Baseline | Repaired |
| --- | --- | --- |
| Requirement count | 25 | 35 |
| job_fit | 0.06410256410256411 | 0.45694444444444443 |
| evidence_scorable_fraction | 1 | 1.0 |
| classified_fraction | 0.5833333333333334 | 0.9710144927536232 |
| supported_requirement_count | 2 | 10 |
| partial_requirement_count | 10 | 12 |
| not_evidenced_requirement_count | 13 | 13 |
| unverifiable_requirement_count | 0 | 0 |

Scores are diagnostic, not the acceptance target. Structural extraction and
coverage semantics changed, so raw percentages alone do not describe
the improvement. Negative-control and paraphrase tests establish the
expected judgments. Historical tailoring sessions and saved CVs were
not rewritten by this audit.

## Extraction warnings

- `concept_spans_not_promoted:1206`
- `uncertain_concept_fallback:4495`
- `uncertain_concept_fallback:4523`
- `uncertain_concept_fallback:4547`
- `concept_spans_not_promoted:6919`
