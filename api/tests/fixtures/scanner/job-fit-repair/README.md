# Job-fit repair regression case

The public ZS LLM Engineer posting and an anonymized document reproduce
extraction and matching defects diagnosed on 2026-10-30. Contact details,
personal URLs, employers, institutions and project names have been removed
or replaced. No session capability, private dossier or PDF is included.

`baseline-extraction.json` and `baseline-evaluations.json` capture historical
scanner output before this repair; they are diagnostic inputs, not golden
expectations for the repaired scanner. Source ranges refer to `job.txt`
(apart from its trailing newline). `cv.json` preserves the relevant wording
and document structure so paraphrase and provenance failures remain visible.

Expected judgments:

- Business-to-technical requirements translation is evidenced in delivery.
- SDLC stages, technical communication, Agile/Scrum and CS degrees are visible.
- RAG/hybrid retrieval is evidenced; missing pipeline duties or fine-tuning
  must not be established merely by an illustrative method name.
- Technical execution and data-driven engineering have relevant evidence;
  resource-allocation and product-outcome qualifiers still need their own
  support rather than being dropped.
- Coding-agent integration does not establish governance or responsible-AI
  guardrails. Docker is not Kubernetes. Catalog volume is not user count.
- Missing cloud, fine-tuning and infrastructure-as-code tools stay absent.
- Unknown fallback concepts expose evaluation uncertainty.

Tests should compare semantic structures, evidence and source offsets;
aggregate score growth is not the acceptance criterion. A held-out role and
negative/negated/future-only examples guard against posting-specific fixes.

`model-spans.json` was captured in one offline inference against the public
job using cached `fastino/gliner2.5-small-v1` revision
`cab1bddfd30fda7b803a4691c41f90378a2d517a` (long-document path, 23 spans).
The integration suite exercises both those actual spans and the model-free
normalization path. Normal tests replay the spans without loading a model.
