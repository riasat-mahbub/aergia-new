export const APPLICATION_STATUSES = [
  "draft",
  "applied",
  "responded",
  "interview",
  "offer",
  "hired",
  "rejected",
  "withdrawn",
] as const;

export type ApplicationStatus = (typeof APPLICATION_STATUSES)[number];
export type CVQualityStatus = "pass" | "warning" | "error";
export type CVQualityIssueCode = "missing_name" | "missing_contact" | "empty_section" | "invalid_link" | "page_overflow";

export interface ExtractedKeyword {
  text: string;
  normalized: string;
  weight: number;
}

export interface MatchEvidence {
  keyword: string;
  section_type: string;
  library_entry_id: string | null;
  source_row_id: string | null;
  field_path: string;
  snippet: string;
}

export interface RelevanceResult {
  score: number;
  matched_weight: number;
  total_weight: number;
  matched_keywords: string[];
  missing_keywords: string[];
  evidence: MatchEvidence[];
  algorithm_version: string;
}

export type RequirementType = "hard_skill" | "responsibility" | "quantitative" | "education" | "certification" | "language" | "project" | "research" | "other";
export type RequirementImportance = "required" | "preferred" | "unknown";

export interface JobRequirement {
  id: string;
  text: string;
  normalized: string;
  canonical?: string | null;
  type: RequirementType;
  required: boolean;
  weight: number;
  constraint?: Record<string, unknown> | null;
  importance?: RequirementImportance | null;
  concepts?: string[];
  constraints?: Array<Record<string, unknown>>;
  source_start?: number | null;
  source_end?: number | null;
  confidence?: number;
  extractor?: string;
  extractor_version?: string;
}

export interface RequirementEvidence {
  section_type: string;
  library_entry_id: string | null;
  source_row_id: string | null;
  field_path: string;
  snippet: string;
  method: "taxonomy" | "constraint" | "fts5" | "fuzzy";
  score: number;
}

export interface RequirementMatch {
  requirement: JobRequirement;
  covered: boolean;
  score: number;
  matched_by: string[];
  best_evidence: RequirementEvidence | null;
  tailoring_feedback?: string[];
}

export interface RequirementRelevanceResult {
  status: "not_evaluated" | "evaluated";
  score: number | null;
  coverage_score?: number | null;
  required_score?: number | null;
  preferred_score?: number | null;
  matched_weight: number;
  total_weight: number;
  covered_requirements: number;
  total_requirements: number;
  requirements: RequirementMatch[];
  algorithm_version: string;
  ai_relevance?: AIRelevanceResult | null;
}

export interface AIRelevanceEvidence {
  section_id: string;
  entry_id?: string | null;
  field_path: string;
  excerpt: string;
}

export interface AIRequirementMatch {
  requirement_id: string;
  coverage: "absent" | "weak" | "partial" | "strong" | "excellent";
  score: number;
  confidence: number;
  evidence: AIRelevanceEvidence[];
  rationale: string;
}

export interface AIRelevanceResult {
  status: "evaluated";
  score: number;
  required_score?: number | null;
  preferred_score?: number | null;
  confidence?: number | null;
  requirements: AIRequirementMatch[];
  rubric_version: string;
  evaluation_mode: "independent_pass" | "same_agent_pass";
  evaluator?: string | null;
}

export type RelevanceAnalysis = RelevanceResult | RequirementRelevanceResult;

export interface ApplicationStatusHistory {
  id: string;
  from_status: ApplicationStatus | null;
  to_status: ApplicationStatus;
  changed_at: string;
}

export interface CVQualityIssue {
  code: CVQualityIssueCode;
  severity: "warning" | "error";
  message: string;
  section_type?: string | null;
  field_path?: string | null;
}

export interface CVQualityResult {
  status: CVQualityStatus;
  page_count: number | null;
  issues: CVQualityIssue[];
}

export type ScannerEvidenceStatus = "supported" | "partial" | "not_evidenced" | "conflicting" | "unverifiable";
export type ScannerEvidenceStrength = "direct_demonstration" | "strong_related_evidence" | "partial_transfer" | "weak_context" | "unsupported";
export type ScannerAnalysisStatus = "evaluated" | "not_evaluated" | "failed";
export type ScannerImportance = "required" | "preferred" | "unknown";
export type ScannerScoreStatus = "available" | "insufficient_scorable_evidence" | "unavailable";
export type ScannerUncertaintyReason =
  | "requirement_not_understood"
  | "ambiguous_evidence"
  | "eligibility_unconfirmed"
  | "processing_failed"
  | "processing_limit";

export interface ScannerCVLocation {
  section_id: string | null;
  section_type: string | null;
  entry_id: string | null;
  field_path: string;
  excerpt: string;
}

export interface ScannerExpressionNode {
  kind: "leaf" | "all" | "any" | "examples";
  id: string;
  concept?: { name: string; family: string | null; source_text: string | null };
  expectation?: { kind: string; qualifier: string | null };
  modifiers?: { optional: boolean; list_semantics: string; scope: string | null };
  children?: ScannerExpressionNode[];
  subject?: ScannerExpressionNode;
  examples?: ScannerExpressionNode[];
  min_supporting_examples?: number;
  source_start?: number | null;
  source_end?: number | null;
}

export interface ScannerRequirement {
  id: string;
  source: {
    original_text: string;
    source_start: number;
    source_end: number;
    section: { title: string | null; purpose: string; confidence: number } | null;
  };
  importance: ScannerImportance;
  family: string;
  weight: number;
  classification?: string;
  concept_group_id?: string | null;
  expression: ScannerExpressionNode;
  contextual_modifiers: Array<{
    kind: "guidance" | "supervision" | "learning_purpose";
    source_text: string;
    scope: string | null;
    confidence: number;
  }>;
}

export interface ScannerExpressionEvaluation {
  node_id: string;
  status: ScannerEvidenceStatus;
  optional: boolean;
  mandatory_total: number;
  mandatory_supported: number;
  evidence_ids: string[];
  children: ScannerExpressionEvaluation[];
  uncertainty_reason?: ScannerUncertaintyReason | null;
  uncertainty_detail?: string | null;
}

export interface ScannerRequirementEvaluation {
  requirement_id: string;
  status: ScannerEvidenceStatus;
  expression: ScannerExpressionEvaluation;
  uncertainty_reason?: ScannerUncertaintyReason | null;
  uncertainty_detail?: string | null;
}

export interface ScannerLexicalTerm {
  id: string;
  term: string;
  canonical_concept_id: string | null;
  variants: string[];
  importance: ScannerImportance;
  source_locations: Array<{
    source_start: number;
    source_end: number;
    section_title: string | null;
    section_purpose: string | null;
    importance: ScannerImportance;
    illustrative_example: boolean;
  }>;
  illustrative_example: boolean;
  visibility: "exact" | "normalized" | "variant" | "absent" | "unverifiable";
  evidence: Array<{ location: ScannerCVLocation; matched_text: string; visibility: "exact" | "normalized" | "variant" }>;
  semantic_support?: ScannerEvidenceStatus | null;
}

export interface ScannerScoreBucketSummary {
  score: number | null;
  scorable_fraction: number;
  scorable_weight: number;
  total_weight: number;
  requirement_count: number;
}

export interface ScannerSemanticScoreSummary {
  status: ScannerScoreStatus;
  job_fit: number | null;
  scorable_fraction: number;
  classified_fraction?: number | null;
  evidence_scorable_fraction?: number | null;
  classification_warning_code?: "low_requirement_classification_coverage" | null;
  qualification_fit: ScannerScoreBucketSummary;
  responsibility_alignment: ScannerScoreBucketSummary;
  preferred_fit: ScannerScoreBucketSummary;
  unclassified_requirement_count: number;
  supported_requirement_count?: number | null;
  partial_requirement_count?: number | null;
  not_evidenced_requirement_count?: number | null;
  conflicting_requirement_count?: number | null;
  unverifiable_requirement_count?: number | null;
  unverifiable_component_count?: number | null;
  supported_count: number;
  partial_count: number;
  not_evidenced_count: number;
  conflicting_count: number;
  unverifiable_count: number;
  required_constraint_conflicts: number;
}

export interface ScannerLexicalScoreSummary {
  status: ScannerScoreStatus;
  visibility_score: number | null;
  scorable_fraction: number;
  exact_count: number;
  normalized_count: number;
  variant_count: number;
  absent_count: number;
  unverifiable_count: number;
}

export interface ScannerPDFScoreSummary {
  status: ScannerScoreStatus;
  recovery_score: number | null;
  scorable_fraction: number;
  scored_check_count: number;
  unavailable_check_count: number;
}

export type AtsFindingSeverity = "pass" | "info" | "recommendation" | "warning";
export type AtsHeadingStatus = "standard" | "recognizable" | "ambiguous" | "nonstandard";
export type AtsDateStatus = "conventional" | "potentially_ambiguous" | "nonstandard";
export type AtsAcronymStatus = "both" | "acronym_only" | "expanded_only" | "absent";

export interface ScannerAtsFinding {
  id: string;
  rule_id: string;
  title: string;
  category: string;
  scope: "common" | "ats_family" | "platform_specific";
  severity: AtsFindingSeverity;
  explanation: string;
  action: string | null;
  affected_items: string[];
  recovered_items: string[];
  missing_items: string[];
  applies_to: string[];
  source_ids: string[];
}

export interface ScannerAtsGuidance {
  schema_version: "ats-guidance-v1";
  version: string;
  common_findings: ScannerAtsFinding[];
  platform_sensitive_findings: ScannerAtsFinding[];
  platforms: Record<string, {
    id: string;
    name: string;
    findings: ScannerAtsFinding[];
    tips: ScannerAtsFinding[];
    source_ids: string[];
  }>;
  heading_conventions: Array<{
    section_id: string;
    section_type: string;
    visible_heading: string;
    canonical_section: string;
    status: AtsHeadingStatus;
    explanation: string;
  }>;
  date_compatibility: Array<{
    section_id: string;
    entry_id: string;
    rendered_text: string;
    status: AtsDateStatus;
    explanation: string;
  }>;
  acronym_coverage: Array<{
    concept: string;
    acronym: string;
    expanded_form: string;
    job_uses_acronym: boolean;
    job_uses_expanded: boolean;
    cv_uses_acronym: boolean;
    cv_uses_expanded: boolean;
    status: AtsAcronymStatus;
    semantic_support: ScannerEvidenceStatus | null;
  }>;
  entry_completeness: Array<{
    section_id: string;
    entry_id: string;
    section_type: string;
    label: string;
    status: "complete" | "incomplete" | "ambiguous";
    missing_fields: string[];
    explanation: string;
  }>;
  summary: {
    platforms_checked: number;
    common_pass_count: number;
    common_warning_count: number;
    recommendation_count: number;
    informational_count: number;
  };
}

export interface ScanResult {
  schema_version: "scanner-v1";
  created_at: string;
  input_fingerprints: {
    job_description_sha256: string;
    cv_content_sha256: string;
    pdf_sha256: string | null;
    render_input_sha256?: string | null;
  };
  versions: {
    extractor_version: string;
    matcher_version: string;
    lexical_version: string;
    quality_version: string;
    pdf_analysis_version: string;
    semantic_score_version?: string | null;
    lexical_score_version?: string | null;
    pdf_score_version?: string | null;
    ats_guidance_version?: string | null;
    semantic_shadow_version?: string | null;
  };
  requirement_extraction: {
    status: "evaluated" | "partial" | "failed";
    requirements: ScannerRequirement[];
    warnings: string[];
  };
  semantic: {
    status: ScannerAnalysisStatus;
    requirements: ScannerRequirementEvaluation[];
    uncertainty_reason?: ScannerUncertaintyReason | null;
    uncertainty_detail?: string | null;
    evidence: Array<{
      id: string;
      locations: ScannerCVLocation[];
      concept_status: ScannerEvidenceStatus;
      expectation_status: ScannerEvidenceStatus;
      confidence: number;
      method: string;
      strength?: ScannerEvidenceStrength;
      constraints?: Array<{ constraint_id: string; status: ScannerEvidenceStatus; evidence_text: string | null; observation?: string | null }>;
    }>;
    summary?: ScannerSemanticScoreSummary | null;
  };
  lexical: {
    status: ScannerAnalysisStatus;
    terms: ScannerLexicalTerm[];
    summary?: ScannerLexicalScoreSummary | null;
  };
  presentation_quality: {
    status: ScannerAnalysisStatus;
    findings: Array<{ code: string; severity: "info" | "warning" | "error"; location: ScannerCVLocation | null; evidence: string | null; explanation: string }>;
    bullet_assessments: Array<{ location: ScannerCVLocation; classification: string }>;
  };
  pdf_recovery: {
    status: "pass" | "warning" | "fail" | "unavailable";
    page_count: number | null;
    checks: Array<{
      code: string;
      status: "pass" | "warning" | "fail" | "unavailable";
      expected_count: number | null;
      recovered_count: number | null;
      evidence: string[];
      expected_items?: string[];
      recovered_items?: string[];
      missing_items?: string[];
      affected_items?: string[];
      explanation: string | null;
    }>;
    summary?: ScannerPDFScoreSummary | null;
  };
  ats_guidance?: ScannerAtsGuidance | null;
}

export interface Application {
  id: string;
  user_id?: string;
  cv_id: string | null;
  company: string;
  role: string;
  job_url: string | null;
  job_description: string;
  notes: string | null;
  status: ApplicationStatus;
  applied_at: string | null;
  next_follow_up_at?: string | null;
  status_history?: ApplicationStatusHistory[];
  extracted_keywords: ExtractedKeyword[];
  scanner_result?: ScanResult | null;
  scanner_summary?: ScannerSemanticScoreSummary | null;
  scanner_status?: "current" | "stale" | "not_scanned" | "needs_rescan";
  relevance: RelevanceAnalysis | Record<string, never>;
  algorithm_version: string;
  quality?: CVQualityResult | Record<string, never>;
  created_at: string;
  updated_at: string;
}

/** The fields shared by linked applications and unlinked tailoring drafts when showing scanner results. */
export type ScannerAnalysisContext = Pick<
  Application,
  "company" | "role" | "cv_id" | "scanner_result" | "scanner_summary" | "scanner_status"
>;

export interface ApplicationCreateData {
  company: string;
  role: string;
  job_description: string;
  job_url?: string;
  notes?: string;
  next_follow_up_at?: string | null;
}

export interface ApplicationUpdateData {
  cv_id?: string | null;
  company?: string;
  role?: string;
  job_description?: string;
  job_url?: string | null;
  notes?: string | null;
  next_follow_up_at?: string | null;
  status?: ApplicationStatus;
  applied_at?: string | null;
}
