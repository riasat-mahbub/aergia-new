import assert from "node:assert/strict";
import test from "node:test";
import type { Application, ScanResult, ScannerExpressionEvaluation, ScannerExpressionNode, ScannerRequirement } from "../types/index.ts";
import { buildScannerReportViewModel, scannerBadgeState } from "./scannerReport.ts";
import { applicationMatchesSearch, scannerJobFitScore } from "./list/applicationPresentation.ts";

const location = (fieldPath: string, excerpt: string) => ({
  section_id: "experience",
  section_type: "experience",
  entry_id: "entry-1",
  field_path: fieldPath,
  excerpt,
});

function leaf(id: string, name: string, expectation = "familiarity"): ScannerExpressionNode {
  return {
    kind: "leaf",
    id,
    concept: { name, family: "hard_skill", source_text: name },
    expectation: { kind: expectation, qualifier: null },
    modifiers: { optional: false, list_semantics: "single", scope: null },
  };
}

function evaluation(node: ScannerExpressionNode, status: ScannerExpressionEvaluation["status"], children: ScannerExpressionEvaluation[] = [], evidenceIds: string[] = []): ScannerExpressionEvaluation {
  return {
    node_id: node.id,
    status,
    optional: node.modifiers?.optional ?? false,
    mandatory_total: children.length || 1,
    mandatory_supported: children.filter((child) => child.status === "supported").length,
    evidence_ids: evidenceIds,
    children,
  };
}

const allRequirement: ScannerRequirement = {
  id: "req-all",
  source: {
    original_text: "Experience with Python and Docker",
    source_start: 0,
    source_end: 36,
    section: { title: "Qualifications", purpose: "candidate_qualifications", confidence: 0.98 },
  },
  importance: "required",
  family: "hard_skill",
  weight: 1,
  expression: {
    kind: "all",
    id: "all-root",
    children: [leaf("python", "Python"), leaf("docker", "Docker")],
  },
  contextual_modifiers: [],
};

const examplesRequirement: ScannerRequirement = {
  id: "req-examples",
  source: {
    original_text: "Participate in team rituals such as standups and demos",
    source_start: 40,
    source_end: 96,
    section: { title: "Responsibilities", purpose: "candidate_responsibilities", confidence: 0.97 },
  },
  importance: "required",
  family: "responsibility",
  weight: 1,
  expression: {
    kind: "examples",
    id: "examples-root",
    subject: leaf("rituals", "Team rituals", "participation"),
    examples: [leaf("standups", "Standups"), leaf("demos", "Demos")],
    min_supporting_examples: 0,
  },
  contextual_modifiers: [],
};

const locationLeaf: ScannerExpressionNode = {
  ...leaf("location", "Toronto or hybrid"),
  constraints: [{
    id: "con-loc",
    kind: "geographic_eligibility",
    source_text: "Located in Toronto or hybrid from the Toronto office",
  }],
};

const locationRequirement: ScannerRequirement = {
  id: "req-location",
  source: {
    original_text: "Located in Toronto or hybrid from the Toronto office",
    source_start: 100,
    source_end: 156,
    section: { title: "Qualifications", purpose: "candidate_qualifications", confidence: 0.96 },
  },
  importance: "required",
  family: "hard_skill",
  weight: 1,
  expression: {
    kind: "all",
    id: "location-root",
    children: [locationLeaf],
  },
  contextual_modifiers: [],
};

const excludedBenefitRequirement: ScannerRequirement = {
  id: "req-benefits",
  source: {
    original_text: "Comprehensive health and dental benefits",
    source_start: 160,
    source_end: 200,
    section: { title: "Benefits", purpose: "benefits", confidence: 0.95 },
  },
  importance: "required",
  family: "hard_skill",
  weight: 1,
  expression: leaf("benefits", "Health and dental benefits"),
  contextual_modifiers: [],
};

function makeResult(): ScanResult {
  const python = leaf("python", "Python");
  const docker = leaf("docker", "Docker");
  const rituals = leaf("rituals", "Team rituals", "participation");
  const standups = leaf("standups", "Standups");
  const demos = leaf("demos", "Demos");
  const allEvaluation = evaluation(
    allRequirement.expression,
    "partial",
    [evaluation(python, "supported", [], ["e-python"]), evaluation(docker, "not_evidenced")],
  );
  const examplesEvaluation = evaluation(
    examplesRequirement.expression,
    "not_evidenced",
    [evaluation(rituals, "not_evidenced"), evaluation(standups, "not_evidenced"), evaluation(demos, "not_evidenced")],
  );
  const locationEvaluation = evaluation(
    locationRequirement.expression,
    "conflicting",
    [evaluation(locationLeaf, "conflicting", [], ["e-location"])],
  );
  return {
    schema_version: "scanner-v1",
    created_at: "2026-09-21T00:00:00Z",
    input_fingerprints: { job_description_sha256: "job", cv_content_sha256: "cv", pdf_sha256: null },
    versions: { extractor_version: "extractor", matcher_version: "matcher", lexical_version: "lexical", quality_version: "quality", pdf_analysis_version: "pdf" },
    requirement_extraction: { status: "evaluated", requirements: [allRequirement, examplesRequirement, locationRequirement, excludedBenefitRequirement], warnings: ["concept_spans_not_promoted:1"] },
    semantic: {
      status: "evaluated",
      requirements: [
        { requirement_id: allRequirement.id, status: "partial", expression: allEvaluation },
        { requirement_id: examplesRequirement.id, status: "not_evidenced", expression: examplesEvaluation },
        { requirement_id: locationRequirement.id, status: "conflicting", expression: locationEvaluation },
      ],
      evidence: [
        { id: "e-python", locations: [location("experience[0].description", "Built Python services")], concept_status: "supported", expectation_status: "supported", confidence: 0.95, method: "skill_identity" },
        {
          id: "e-location",
          locations: [location("experience[0].location", "Remote — Lisbon, Portugal")],
          concept_status: "conflicting",
          expectation_status: "conflicting",
          confidence: 0.92,
          method: "semantic",
          constraints: [{
            constraint_id: "con-loc",
            status: "conflicting",
            evidence_text: "Remote — Lisbon, Portugal",
            observation: "missing_required_location",
          }],
        },
      ],
      summary: {
        status: "available",
        job_fit: 0.51,
        scorable_fraction: 1,
        classified_fraction: 1,
        evidence_scorable_fraction: 1,
        classification_warning_code: null,
        qualification_fit: { score: 0.5, scorable_fraction: 1, scorable_weight: 1, total_weight: 1, requirement_count: 1 },
        responsibility_alignment: { score: 0, scorable_fraction: 1, scorable_weight: 1, total_weight: 1, requirement_count: 1 },
        preferred_fit: { score: null, scorable_fraction: 0, scorable_weight: 0, total_weight: 0, requirement_count: 0 },
        unclassified_requirement_count: 0,
        supported_requirement_count: 0,
        partial_requirement_count: 1,
        not_evidenced_requirement_count: 1,
        conflicting_requirement_count: 0,
        unverifiable_requirement_count: 0,
        unverifiable_component_count: 0,
        supported_count: 0,
        partial_count: 1,
        not_evidenced_count: 1,
        conflicting_count: 0,
        unverifiable_count: 0,
        required_constraint_conflicts: 0,
      },
    },
    lexical: {
      status: "evaluated",
      terms: [
        { id: "term-python", term: "Python", canonical_concept_id: "python", variants: [], importance: "required", source_locations: [], illustrative_example: false, visibility: "exact", evidence: [{ location: location("skills", "Python"), matched_text: "Python", visibility: "exact" }], semantic_support: "supported" },
        { id: "term-docker", term: "Docker", canonical_concept_id: "docker", variants: [], importance: "required", source_locations: [], illustrative_example: false, visibility: "absent", evidence: [], semantic_support: "supported" },
        { id: "term-standups", term: "Standups", canonical_concept_id: "standups", variants: [], importance: "required", source_locations: [{ source_start: 75, source_end: 83, section_title: "Responsibilities", section_purpose: "candidate_responsibilities", importance: "required", illustrative_example: true }], illustrative_example: true, visibility: "absent", evidence: [], semantic_support: "not_evidenced" },
      ],
      summary: { status: "available", visibility_score: 0.5, scorable_fraction: 1, exact_count: 1, normalized_count: 0, variant_count: 0, absent_count: 2, unverifiable_count: 0 },
    },
    presentation_quality: { status: "evaluated", findings: [], bullet_assessments: [] },
    pdf_recovery: { status: "unavailable", page_count: null, checks: [], summary: null },
  } as ScanResult;
}

function application(result: ScanResult | null, scannerStatus: Application["scanner_status"] = result ? "current" : "not_scanned"): Application {
  return {
    id: "application-1",
    cv_id: "cv-1",
    company: "Example Co",
    role: "Engineer",
    job_url: null,
    job_description: "A job",
    notes: null,
    status: "draft",
    applied_at: null,
    extracted_keywords: [],
    algorithm_version: "legacy",
    created_at: "2026-09-21T00:00:00Z",
    updated_at: "2026-09-21T00:00:00Z",
    scanner_result: result,
    scanner_status: scannerStatus,
  };
}

test("list fit filters use percentage values, compact summaries and freshness", () => {
  const row = application(null, "current");
  const summary = makeResult().semantic.summary!;
  row.scanner_summary = summary;
  assert.equal(scannerJobFitScore(row), 0.51);
  assert.equal(applicationMatchesSearch(row, "jobfit:>=50"), true);
  assert.equal(applicationMatchesSearch(row, "jobfit:>60"), false);
  assert.equal(applicationMatchesSearch(row, "jobfit:51"), true);
  summary.job_fit = 0;
  assert.equal(applicationMatchesSearch(row, "jobfit:0"), true);
  row.scanner_status = "stale";
  assert.equal(applicationMatchesSearch(row, "jobfit:0"), false);
  row.scanner_status = "current";
  summary.job_fit = null;
  assert.equal(applicationMatchesSearch(row, "jobfit:0"), false);
});

test("builds a user-facing report without exposing expression node kinds", () => {
  const report = buildScannerReportViewModel(makeResult(), application(makeResult()));
  assert.match(report.requirements[0].explanation, /skill is found in this CV/);
  assert.equal(report.requirements[0].components[0].evidence[0].identityMatch, true);
  assert.equal(report.score.jobFit, 0.51);
  assert.equal(report.score.partialCount, 1);
  assert.equal(report.requirements[0]?.components.map((item) => item.title).join(", "), "Python, Docker");
  assert.equal(report.requirements[1]?.components.find((item) => item.title === "Standups")?.illustrative, true);
  assert.equal(report.keywords.safeWording[0]?.term, "Docker");
  assert.equal(report.keywords.employerVocabulary[0]?.term, "Standups");
  assert.equal(report.diagnostics.extractionWarnings[0], "concept_spans_not_promoted:1");
});

test("keeps employer copy out of Job Fit and buckets candidate-facing classifications", () => {
  const result = makeResult();
  const addRequirement = (id: string, text: string, classification: string, importance: ScannerRequirement["importance"], family: string): ScannerRequirement => ({
    id,
    source: {
      original_text: text,
      source_start: 100,
      source_end: 100 + text.length,
      section: { title: "Additional information", purpose: "employer_information", confidence: 0.99 },
    },
    importance,
    family,
    weight: 1,
    classification,
    expression: leaf(`${id}-leaf`, text),
    contextual_modifiers: [],
  });
  result.requirement_extraction.requirements.push(
    addRequirement("apply-link", "Click here to apply", "employer_description", "required", "hard_skill"),
    addRequirement("benefits", "Your financial security includes a pension", "benefit", "required", "hard_skill"),
    addRequirement("preferred-req", "Experience with scalable engineering tools", "candidate_preference", "required", "hard_skill"),
    addRequirement("responsibility-req", "Build tools for engineering teams", "job_responsibility", "required", "hard_skill"),
  );

  const report = buildScannerReportViewModel(result, application(result));

  assert.deepEqual(report.requirements.map(({ id }) => id), ["req-all", "req-examples", "req-location", "preferred-req", "responsibility-req"]);
  assert.equal(report.requirements.find(({ id }) => id === "preferred-req")?.bucket, "preferred");
  assert.equal(report.requirements.find(({ id }) => id === "responsibility-req")?.bucket, "responsibility");
  assert.equal(report.gaps.some(({ sourceText }) => sourceText.includes("pension") || sourceText.includes("apply")), false);
});

test("surfaces constraint observations, quote-backed conflicts, and excluded employer passages", () => {
  const result = makeResult();
  const report = buildScannerReportViewModel(result, application(result));
  const location = report.requirements.find(({ id }) => id === "req-location")!;

  assert.equal(location.constraints[0]?.observationLabel, "Required location missing");
  assert.equal(location.constraints[0]?.kindLabel, "Location eligibility");
  assert.equal(location.constraints[0]?.sourceText, "Located in Toronto or hybrid from the Toronto office");
  assert.equal(location.constraints[0]?.evidenceText, "Remote — Lisbon, Portugal");
  assert.match(location.explanation, /^Your CV says “Remote — Lisbon, Portugal”, which conflicts with this requirement and needs review\.$/);

  assert.equal(report.exclusions.count, 1);
  assert.deepEqual(report.exclusions.purposeLabels, ["Benefits"]);
});

test("uses known section purpose to filter legacy rows without classification", () => {
  const result = makeResult();
  const legacyRow = (id: string, text: string, purpose: string): ScannerRequirement => ({
    id,
    source: {
      original_text: text,
      source_start: 120,
      source_end: 120 + text.length,
      section: { title: "Additional information", purpose, confidence: 0.8 },
    },
    importance: "required",
    family: "hard_skill",
    weight: 1,
    expression: leaf(`${id}-leaf`, text),
    contextual_modifiers: [],
  });
  result.requirement_extraction.requirements.push(
    legacyRow("legacy-employer", "About the company", "employer_information"),
    legacyRow("legacy-benefit", "Pension plan", "benefits"),
    legacyRow("legacy-application", "Click here to apply", "application_process"),
    legacyRow("legacy-unknown", "Legacy requirement with unknown section", "unknown"),
  );

  const report = buildScannerReportViewModel(result, application(result));

  assert.equal(report.requirements.some(({ id }) => id.startsWith("legacy-employer") || id.startsWith("legacy-benefit") || id.startsWith("legacy-application")), false);
  assert.equal(report.requirements.some(({ id }) => id === "legacy-unknown"), true);
});

test("keeps badge states explicit for current, stale, and not-scanned applications", () => {
  const result = makeResult();
  assert.equal(scannerBadgeState(application(result)).label, "Job Fit 51%");
  assert.match(scannerBadgeState(application(result, "stale")).label, /Update needed/);
  assert.equal(scannerBadgeState(application(null)).label, "Analyze CV");
});

test("missing semantic evaluations are uncertainty rather than candidate gaps", () => {
  const result = makeResult();
  result.semantic.status = "failed";
  result.semantic.requirements = [];
  const report = buildScannerReportViewModel(result, application(result));
  assert.ok(report.requirements.length > 0);
  assert.ok(report.requirements.every((item) => item.status === "unverifiable"));
  assert.ok(report.requirements.every((item) => item.statusLabel === "Couldn’t evaluate"));
  assert.ok(report.requirements.every((item) => item.explanation === "The analysis could not determine whether your CV supports this requirement."));
  assert.ok(report.requirements.every((item) => item.components.every((component) =>
    component.status !== "unverifiable"
      || component.uncertaintyExplanation?.startsWith("The analysis could not evaluate "),
  )));
  assert.ok(report.requirements.every((item) => !item.explanation.includes("does not currently show")));
});

test("projects each explicit uncertainty reason into plain language without changing summary scores", () => {
  const cases = [
    ["requirement_not_understood", /couldn’t interpret/],
    ["ambiguous_evidence", /could have more than one meaning/],
    ["eligibility_unconfirmed", /doesn’t confirm the eligibility condition/],
    ["processing_failed", /didn’t finish evaluating/],
    ["processing_limit", /couldn’t assess .* within its limits/],
  ] as const;

  for (const [reason, expected] of cases) {
    const result = makeResult();
    const evaluation = result.semantic.requirements.find((item) => item.requirement_id === "req-all")!;
    evaluation.status = "unverifiable";
    evaluation.uncertainty_reason = reason;
    evaluation.expression.status = "unverifiable";
    evaluation.expression.uncertainty_reason = reason;
    const docker = evaluation.expression.children[1]!;
    docker.status = "unverifiable";
    docker.uncertainty_reason = reason;

    const report = buildScannerReportViewModel(result, application(result));
    const requirement = report.requirements.find((item) => item.id === "req-all")!;
    const component = requirement.components.find((item) => item.title === "Docker")!;

    assert.equal(requirement.status, "unverifiable");
    assert.equal(requirement.statusLabel, "Couldn’t evaluate");
    assert.match(requirement.explanation, expected);
    assert.match(component.uncertaintyExplanation ?? "", expected);
    assert.equal(report.score.jobFit, 0.51);
    assert.equal(report.score.partialCount, 1);
    assert.equal(report.score.notShownCount, 1);
  }
});

test("falls back to expression or analysis-level uncertainty details for missing requirement reasons", () => {
  const result = makeResult();
  const evaluation = result.semantic.requirements.find((item) => item.requirement_id === "req-all")!;
  evaluation.status = "unverifiable";
  evaluation.expression.status = "unverifiable";
  evaluation.expression.uncertainty_reason = "processing_limit";
  const firstReport = buildScannerReportViewModel(result, application(result));
  assert.match(firstReport.requirements.find((item) => item.id === "req-all")!.explanation, /couldn’t assess .* within its limits/);

  result.semantic.requirements = [];
  result.semantic.status = "failed";
  result.semantic.uncertainty_reason = "processing_failed";
  result.semantic.uncertainty_detail = "The analysis stopped before this requirement could be checked.";
  const failedReport = buildScannerReportViewModel(result, application(result));
  assert.ok(failedReport.requirements.every((item) => item.explanation === result.semantic.uncertainty_detail));

  result.requirement_extraction.requirements = [];
  result.semantic.summary!.status = "unavailable";
  result.semantic.summary!.job_fit = null;
  result.semantic.uncertainty_reason = "processing_limit";
  result.semantic.uncertainty_detail = "The job description could not be assessed within this analysis.";
  const emptyReport = buildScannerReportViewModel(result, application(result));
  assert.equal(emptyReport.requirements.length, 0);
  assert.equal(emptyReport.score.status, "unavailable");
  assert.equal(emptyReport.score.jobFit, null);
  assert.equal(emptyReport.score.unavailableReason, "The job description could not be assessed within this analysis.");
});

test("shows uncertainty on a partial component without changing its status", () => {
  const result = makeResult();
  const evaluation = result.semantic.requirements.find((item) => item.requirement_id === "req-all")!;
  const docker = evaluation.expression.children[1]!;
  docker.status = "partial";
  docker.uncertainty_reason = "eligibility_unconfirmed";

  const report = buildScannerReportViewModel(result, application(result));
  const requirement = report.requirements.find((item) => item.id === "req-all")!;
  const dockerComponent = requirement.components.find((item) => item.title === "Docker")!;

  assert.equal(requirement.status, "partial");
  assert.equal(dockerComponent.status, "partial");
  assert.match(dockerComponent.uncertaintyExplanation ?? "", /doesn’t confirm the eligibility condition/);
  assert.match(requirement.explanation, /could not be fully confirmed/);
  assert.equal(report.score.jobFit, 0.51);
});

test("prefers trimmed, user-facing detail and keeps not shown separate from unknown", () => {
  const result = makeResult();
  const evaluation = result.semantic.requirements.find((item) => item.requirement_id === "req-all")!;
  evaluation.status = "unverifiable";
  evaluation.uncertainty_reason = "ambiguous_evidence";
  evaluation.uncertainty_detail = "  The CV entry could describe a different kind of work.  ";
  evaluation.expression.status = "unverifiable";
  const docker = evaluation.expression.children[1]!;
  docker.status = "unverifiable";
  docker.uncertainty_reason = "ambiguous_evidence";
  docker.uncertainty_detail = "  The Docker reference may describe a different use.  ";

  const report = buildScannerReportViewModel(result, application(result));
  const requirement = report.requirements.find((item) => item.id === "req-all")!;
  const dockerComponent = requirement.components.find((item) => item.title === "Docker")!;
  const notShownRequirement = report.requirements.find((item) => item.id === "req-examples")!;

  assert.equal(requirement.explanation, "The CV entry could describe a different kind of work.");
  assert.equal(dockerComponent.uncertaintyExplanation, "The Docker reference may describe a different use.");
  assert.equal(dockerComponent.status, "unverifiable");
  assert.equal(notShownRequirement.status, "not_evidenced");
  assert.equal(notShownRequirement.statusLabel, "Not shown");
  assert.match(notShownRequirement.explanation, /does not show evidence/);
});

test("unevaluable lexical terms are not presented as visible keywords", () => {
  const result = makeResult();
  result.lexical.terms[0]!.visibility = "unverifiable";
  result.lexical.terms[0]!.semantic_support = null;
  const report = buildScannerReportViewModel(result, application(result));
  assert.equal(report.keywords.visible.some((item) => item.id === result.lexical.terms[0]!.id), false);
});

test("compact list metadata and full detail produce the same fit badge", () => {
  const result = makeResult();
  const detail = application(result);
  const summaryOnly = { ...detail, scanner_result: undefined, scanner_summary: result.semantic.summary };
  assert.deepEqual(scannerBadgeState(summaryOnly), scannerBadgeState(detail));
  assert.match(scannerBadgeState({ ...summaryOnly, scanner_status: "stale" }).label, /Update needed/);
});

test("an unevaluable scan is distinct from a CV that has never been scanned", () => {
  const result = makeResult();
  result.semantic.summary!.job_fit = null;
  result.semantic.summary!.status = "insufficient_scorable_evidence";
  result.semantic.summary!.classified_fraction = 0;
  result.semantic.summary!.classification_warning_code = "low_requirement_classification_coverage";
  const badge = scannerBadgeState(application(result));
  assert.match(badge.label, /Couldn’t evaluate/);
  assert.match(badge.reason!, /could not categorize/);
  assert.equal(badge.score, null);
  assert.match(buildScannerReportViewModel(result, application(result)).score.unavailableReason!, /could not categorize/);
  assert.equal(scannerBadgeState(application(null)).label, "Analyze CV");
});

test("does not describe unevaluable components as missing candidate evidence", () => {
  const result = makeResult();
  const entry = result.semantic.requirements.find((item) => item.requirement_id === "req-all")!;
  entry.expression.children[1].status = "unverifiable";
  const report = buildScannerReportViewModel(result, application(result));
  const requirement = report.requirements.find((item) => item.id === "req-all")!;
  assert.equal(requirement.status, "partial");
  assert.match(requirement.explanation, /could not evaluate Docker/);
  assert.doesNotMatch(requirement.explanation, /Docker still needs evidence/);
  assert.equal(requirement.components.find((item) => item.title === "Docker")?.status, "unverifiable");
});

test("maps ATS guidance into explainable common and platform findings", () => {
  const result = makeResult();
  result.ats_guidance = {
    schema_version: "ats-guidance-v1",
    version: "ats-guidance-v1",
    common_findings: [{
      id: "heading-experience",
      rule_id: "conventional_section_headings",
      title: "Conventional section heading",
      category: "headings",
      scope: "common",
      severity: "warning",
      explanation: "Use a conventional label.",
      action: "Review the heading.",
      affected_items: ["What I did"],
      recovered_items: [],
      missing_items: [],
      applies_to: [],
      source_ids: [],
    }],
    platform_sensitive_findings: [],
    platforms: {
      workday: { id: "workday", name: "Workday", findings: [], tips: [], source_ids: [] },
    },
    heading_conventions: [],
    date_compatibility: [],
    acronym_coverage: [],
    entry_completeness: [],
    summary: { platforms_checked: 14, common_pass_count: 1, common_warning_count: 1, recommendation_count: 0, informational_count: 0 },
  };
  const report = buildScannerReportViewModel(result, application(result));

  assert.equal(report.ats.guidance.available, true);
  assert.equal(report.ats.status, "needs_attention");
  assert.equal(report.ats.guidance.commonFindings[0]?.severityLabel, "Needs attention");
  assert.equal(report.ats.guidance.commonFindings[0]?.affected_items[0], "What I did");
  assert.equal(report.ats.guidance.summary?.platforms_checked, 14);
});
