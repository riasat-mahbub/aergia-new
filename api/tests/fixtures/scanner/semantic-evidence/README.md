# Semantic evidence benchmark corpus

`cases.json` contains 14 manually written synthetic job/CV pairs, covering
banking, customer support, and software/AI. It does not contain candidate
identities or copied text from local application records. The examples were
shaped by broad audit failure patterns: compound duties, partial scope,
missing credentials, explicitly negated and future claims, boilerplate, and
eligibility details that are absent from the CV.

Each criterion has a job-source sentence, a candidate-evidence hypothesis, a
gold status, and exact entry-local reference excerpts where evidence exists.
The `scanner_concepts` field retains the initial concept annotations for
inspection. The rule-path baseline now runs full source clauses through the
production normalizer and matcher without learned GLiNER spans; it preserves
qualifiers and expression structure. It is a deterministic rule-path baseline,
not a complete extraction-model benchmark. Local semantic judges assess the
hand-written full hypothesis directly. `excluded_job_text` records employer/benefit boilerplate that should
not become candidate requirements.

Cases marked `development` are useful for adapter and parser iteration. Cases
marked `held_out` should remain separate when comparing a changed assessor.
This small synthetic set is a regression aid, not a production promotion
gate or a substitute for a separately approved real-world evaluation.

Run `cd api && .venv/bin/python -m app.commands.scanner_benchmark --help` for
the scanner, lexical, local NLI, local JSON and plugin adapters. Model artifacts
must already be installed; the benchmark does not download them. Aggregate
reports contain a corpus hash, labels/counts, provenance metrics and latency,
with no job or CV text. `BenchmarkCase.as_dict()` omits gold labels and reference
anchors so it is suitable as the serializable input to an assessor plugin.
