# Job-fit repair completion record

The repair recognizes existing CV evidence for requirements translation,
SDLC, communication, Agile and compatible degrees. It preserves missing
delivery duties, scale, product outcomes and resource-allocation obligations.
It does not add facts to CVs or lower scoring thresholds.

## Behavior and scope

- Source splitting preserves abbreviations, parenthetical examples, bullet
  boundaries and offsets. Standard “What You'll Bring” headings are recognized.
- Reusable concepts replace sentence-shaped fallbacks for common professional
  practices. Governance, guardrails, model integration and coding assistance
  keep distinct meanings.
- Contextual matching recognizes ordinary paraphrases and additional delivery
  verbs. Passive posting/course mentions, negation and future intent do not
  establish practical tool use.
- Degree level, field and evidence remain within the same education entry.
  A qualifying degree can satisfy the requirement despite another unrelated
  credential; separate insufficient entries cannot be combined into proof.
- Unassessable fallback requirements use `unverifiable` without invented CV
  evidence. The report distinguishes uncertainty from missing evidence.
- ANY scoring no longer treats a perfect score over only assessable pieces
  as a fully assessed alternative. Existing weights and thresholds are unchanged.

Behavior versions are extractor `gliner2.5-structured-v12`, matcher
`job-fit-v4`, and semantic scoring `job-fit-v5`. Public payloads, database
shape and renderer version remain unchanged. Upgrade tests verify that old
tailoring contexts become stale without rewriting their snapshots or hashes.

## Reproduction and validation

The [before/after audit](2026-10-30-job-fit-repair-audit.md) uses the same
anonymized CV on both sides. The pinned cached GLiNER model was run offline
on the public posting and produced 23 spans through the long-document path.
Ordinary tests replay the captured spans without loading the model.

Reproduce the audit from `api/`:

```bash
PYTHONPATH=. .venv/bin/python scripts/audit_job_fit_repair.py
```

The audit's requirement count changes from 25 to 35 because qualifications
previously missed under the heading are now extracted and abbreviation splits
are corrected. The score difference is not an acceptance target and does not
mean every former gap was a scanner error. Genuine cloud, governance,
guardrail, fine-tuning and production-scale gaps remain.

Focused matching/integration checks passed, including the held-out inventory
role and existing AlayaCare and Convverge fixtures. Extraction, aggregation
and scoring checks also passed. Frontend report tests, lint, typecheck,
architecture fixtures/checks, codegen verification and tailoring helper tests
passed. The full backend suite passed **1,067 tests, one skipped**. Independent
review then found missing “no” negation, a “not only” false negative and an
unspecified degree-field edge case. All were corrected; the final focused
matching/integration suite passed **107 tests**, with Ruff and diff checks clean.
The final release smoke gate passed the SSR, CSP, API gateway and auth-cookie
flow. Existing frontend dependency/generated-file/chunk-size warnings and
backend dependency deprecations remain unrelated to this repair.

## Scoped rollout

The affected application's dry run succeeded with one scan and zero failures;
all result writes were rolled back. It first detected stale extractor,
matcher and scoring versions. A later forced dry run exercised the final
matcher even when the stored result had become current during the session.

From `api/`, the existing command accepts a selected application ID:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=2 \
  .venv/bin/python -m app.commands.scanner_backfill \
  --application-id <application-id> --dry-run --force
```

Persisting a rescan is a separate rollout action: use the application’s
Rescan control or rerun the command without `--dry-run` only when authorized.
Start a new tailoring session after a stale-context response. Do not reuse
old preview/hash bindings against a new context. No broad rescan, profile
rewrite, automatic acceptance or deployment was performed by this repair.
