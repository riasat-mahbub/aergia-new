"""Reproduce the anonymized repair audit offline using captured model spans.

Run from api/: PYTHONPATH=. .venv/bin/python scripts/audit_job_fit_repair.py
No model loading, application database access, or scan persistence occurs.
"""

import json
from datetime import date
from pathlib import Path

from app.scanner.extraction import SCANNER_EXTRACTOR_VERSION, extract_requirements_from_entities
from app.scanner.service import MATCHER_VERSION, ScannerService

api_root = Path(__file__).resolve().parents[1]
root=api_root / 'tests/fixtures/scanner/job-fit-repair'
job=(root/'job.txt').read_text()
cv=json.loads((root/'cv.json').read_text())
spans=json.loads((root/'model-spans.json').read_text())
baseline=json.loads((root/'baseline-extraction.json').read_text())
old_evaluations={r['requirement_id']:r['status'] for r in json.loads((root/'baseline-evaluations.json').read_text())}
baseline_summary=json.loads((root/'baseline-summary.json').read_text())['semantic_summary']
version=f"{spans['model']}@{spans['revision']}+{SCANNER_EXTRACTOR_VERSION}"
extraction=extract_requirements_from_entities(job,spans['spans'],extractor_version=version)
scan=ScannerService().scan_with_extraction(job,cv,extraction,as_of=date(2026,10,30))
evaluations={r.requirement_id:r for r in scan.semantic.requirements}
fragments=[
 ('Architecture','Take ownership of architecture'),
 ('Requirements translation','Translate business to technical requirements'),
 ('Technical execution','Own technical execution'),
 ('Data-driven decisions','Data driven decision making'),
 ('LLM pipelines','Design, develop and deploy LLM based pipelines'),
 ('SDLC duties','Responsible for the complete software development lifecycle'),
 ('Databricks/governance','Utilize Databricks'),
 ('Responsible-AI guardrails','prompt and response guardrails'),
 ('DevOps','Implement DevOps practices'),
 ('Education','Bachelor’s degree'),
 ('Cloud platforms','Proficient in cloud platforms'),
 ('Infrastructure as code','Terraform scripts'),
 ('Communication','Strong communication skills'),
 ('SDLC practice','Experience of SDLC'),
 ('Agile','Experience with Agile methodology'),
]
lines=[
 '# Job-fit repair: anonymized before/after audit',
 '',
 'Generated from the unchanged anonymized CV and public posting. Baseline is',
 'the recorded pre-fix result; repaired analysis replays actual cached-model',
 'spans through the new extractor and matcher. No CV wording was changed.',
 '',
 f'- Extractor: `{version}`',
 f'- Matcher: `{MATCHER_VERSION}`',
 f'- Semantic scoring: `{scan.versions.semantic_score_version}`',
 f"- Model inference: offline, {spans['inference_path']} path, {len(spans['spans'])} captured spans.",
 '',
 '| Requirement | Baseline | Repaired |',
 '| --- | --- | --- |',
]
for label,fragment in fragments:
 old=next((r for r in baseline['requirements'] if fragment.casefold() in r['source']['original_text'].casefold()),None)
 new=next((r for r in extraction.requirements if fragment.casefold() in r.source.original_text.casefold()),None)
 old_status=old_evaluations[old['id']] if old else 'not extracted'
 new_status=evaluations[new.id].status.value if new else 'not extracted'
 lines.append(f'| {label} | {old_status} | {new_status} |')
summary=scan.semantic.summary.model_dump(mode='json')
lines += ['', '## Coverage diagnostics', '', '| Diagnostic | Baseline | Repaired |','| --- | --- | --- |',f"| Requirement count | {len(baseline['requirements'])} | {len(extraction.requirements)} |"]
for key in ['job_fit','evidence_scorable_fraction','classified_fraction','supported_requirement_count','partial_requirement_count','not_evidenced_requirement_count','unverifiable_requirement_count']:
 lines.append(f'| {key} | {baseline_summary[key]} | {summary[key]} |')
lines += ['', 'Scores are diagnostic, not the acceptance target. Structural extraction and',
          'coverage semantics changed, so raw percentages alone do not describe',
          'the improvement. Negative-control and paraphrase tests establish the',
          'expected judgments. Historical tailoring sessions and saved CVs were',
          'not rewritten by this audit.', '', '## Extraction warnings', '']
lines += [f'- `{warning}`' for warning in extraction.warnings] or ['None.']
target=api_root.parent / 'docs/verification/2026-10-30-job-fit-repair-audit.md'
target.parent.mkdir(parents=True,exist_ok=True)
target.write_text('\n'.join(lines)+'\n')
print(target)
print(json.dumps({'requirements':len(extraction.requirements),'summary':summary},indent=2))

