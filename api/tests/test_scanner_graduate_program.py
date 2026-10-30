"""Public graduate-posting regressions; no candidate identity or model loading."""

import json
from pathlib import Path

import pytest

from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.requirements import ExamplesExpression, RequirementLeaf, SectionPurpose
from app.scanner.results import EvidenceStatus
from app.scanner.scoring import score_semantic_analysis

FIXTURE = Path(__file__).parent / 'fixtures/scanner/graduate-program'


def leaves(node):
    if isinstance(node, RequirementLeaf):
        return [node]
    children = [node.subject, *node.examples] if isinstance(node, ExamplesExpression) else node.children
    return [leaf for child in children for leaf in leaves(child)]


@pytest.fixture(params=['rules', 'model'])
def extraction(request):
    source = (FIXTURE / 'job.txt').read_text()
    entities = {} if request.param == 'rules' else json.loads((FIXTURE / 'model-spans.json').read_text())['spans']
    return extract_requirements_from_entities(source, entities)


def requirement(extraction, prefix):
    return next(r for r in extraction.requirements if r.source.original_text.startswith(prefix))


def test_qualification_headings_admit_all_candidate_bullets(extraction):
    for prefix in ['Bachelor', 'Less than three years', 'Foundational knowledge of databases',
                   'A proven ability to bridge', 'Strong aptitude for systems thinking',
                   'Demonstrated leadership', 'Exposure to collaborative project tools']:
        r = requirement(extraction, prefix)
        assert r.source.section.purpose is SectionPurpose.CANDIDATE_QUALIFICATIONS
        assert r.importance.value == 'required'
    source = (FIXTURE / 'job.txt').read_text()
    for r in extraction.requirements:
        assert source[r.source.source_start:r.source.source_end] == r.source.original_text


def test_program_growth_and_networking_are_not_candidate_obligations(extraction):
    assert not any(
        any(text in r.source.original_text for text in [
            'join other interns and grads attending', 'Accelerate your growth',
            'This program prepares you', 'video interview', 'unofficial transcripts',
        ]) for r in extraction.requirements
    )


def test_data_science_duty_keeps_all_subjects(extraction):
    r = requirement(extraction, 'Explore complex enterprise datasets')
    names = {leaf.concept.name for leaf in leaves(r.expression)}
    assert {'exploratory data analysis', 'predictive modelling', 'agentic AI'} <= names


def test_etl_data_models_and_scale_are_separate_obligations(extraction):
    r = requirement(extraction, 'Design and maintain scalable ETL')
    names = {leaf.concept.name for leaf in leaves(r.expression)}
    assert {'ETL pipelines', 'data modelling', 'system scalability'} <= names
    cv = {'sections': [{'id': 'projects', 'type': 'projects', 'data': [
        {'id': 'p', 'description': 'Built ETL pipelines and designed data models with Python and SQL.'}
    ]}]}
    result = evaluate_semantic_coverage([r], cv)
    assert result.requirements[0].status is EvidenceStatus.PARTIAL


def test_degree_level_alternatives_share_fields_without_becoming_a_checklist(extraction):
    r = requirement(extraction, "Bachelor's degree")
    for degree in ['Master of Computer Science', 'College diploma in Mathematics']:
        cv = {'sections': [{'id': 'education', 'type': 'education', 'data': [
            {'id': 'credential', 'degree': degree}
        ]}]}
        result = evaluate_semantic_coverage([r], cv)
        assert result.requirements[0].status is EvidenceStatus.SUPPORTED, degree


def test_qualifications_reach_the_score_and_oop_is_not_an_opaque_sentence(extraction):
    r = requirement(extraction, 'Familiarity with basic object-oriented')
    names = {leaf.concept.name for leaf in leaves(r.expression)}
    assert 'object-oriented programming' in names
    assert all(len(name.split()) < 8 for name in names)
    cv = {'sections': [{'id': 'skills', 'type': 'skills', 'data': [
        {'id': 's', 'category': 'Engineering', 'items': ['Python', 'Object-oriented programming', 'Git']}
    ]}]}
    result = evaluate_semantic_coverage(extraction.requirements, cv)
    summary = score_semantic_analysis(result, extraction.requirements)
    assert summary.qualification_fit.requirement_count >= 6
    assert summary.qualification_fit.total_weight > 0


def test_unseen_compound_headings_and_negative_cloud_control():
    source = ('Education and Eligibility\nBachelor degree in Computer Science.\n'
              'Core Capabilities and Technical Skills\nFamiliarity with Kubernetes.\n')
    extraction = extract_requirements_from_entities(source, {})
    assert len(extraction.requirements) == 2
    result = evaluate_semantic_coverage(extraction.requirements, {'sections': []})
    assert result.requirements[1].status is EvidenceStatus.NOT_EVIDENCED


def test_agile_is_an_alternative_to_the_parenthesized_project_tools(extraction):
    r = requirement(extraction, 'Exposure to collaborative project tools')
    cv = {'sections': [{'id': 'work', 'type': 'experience', 'data': [
        {'id': 'job', 'description': 'Delivered client features in an Agile/Scrum team.'}
    ]}]}
    result = evaluate_semantic_coverage([r], cv)
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED


def test_communication_alone_does_not_prove_visualization_tools(extraction):
    r = requirement(extraction, 'Comfortable preparing and presenting data insights')
    cv = {'sections': [{'id': 'work', 'type': 'experience', 'data': [
        {'id': 'job', 'description': 'Communicated technical findings across disciplines.'}
    ]}]}
    result = evaluate_semantic_coverage([r], cv)
    assert result.requirements[0].status is not EvidenceStatus.SUPPORTED


def test_unparsed_build_and_scale_sentence_is_uncertain_not_candidate_absence(extraction):
    r = requirement(extraction, 'As a Technology Services')
    result = evaluate_semantic_coverage([r], {'sections': []})
    assert result.requirements[0].status is EvidenceStatus.UNVERIFIABLE
    assert not result.evidence


@pytest.mark.parametrize('heading', ['Must-have:', "What You'll Need", 'What do you need to succeed?'])
def test_common_required_headings_do_not_drop_skills_or_admit_benefits(heading):
    source = f'{heading}\nPython and Docker.\nWhat’s in it for you?\nFlexible work/life balance options.\n'
    extraction = extract_requirements_from_entities(source, {})
    assert len(extraction.requirements) == 1
    assert extraction.requirements[0].importance.value == 'required'
    assert extraction.requirements[0].source.section.purpose is SectionPurpose.CANDIDATE_QUALIFICATIONS
