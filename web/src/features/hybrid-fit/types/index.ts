export type HybridFitStatus = "not_reviewed" | "current" | "stale" | "pending";
export type HybridFitReportStatus = "not_reviewed" | "current" | "stale";
export type HybridFitSessionState = "created" | "exchanged" | "submitted" | "expired" | "stale";
export type HybridFitEvidenceStatus = "supported" | "partial" | "not_evidenced" | "conflicting" | "unverifiable";

export interface HybridFitSessionSummary {
  session_id: string;
  status: HybridFitSessionState;
  expires_at: string;
  created_at: string;
  submitted_at: string | null;
}

export interface HybridFitSessionCreateResponse {
  session_id: string;
  session_url: string;
  code: string;
  expires_at: string;
}

export interface HybridFitCVLocation {
  section_id: string | null;
  section_type: string | null;
  entry_id: string | null;
  field_path: string;
  excerpt: string;
}

export interface HybridFitConstraintEvidence {
  constraint_id: string;
  status: HybridFitEvidenceStatus;
  evidence_text: string | null;
  observation: string | null;
}

export interface HybridFitRequirement {
  id: string;
  source: { original_text: string; source_start: number; source_end: number };
  importance: "required" | "preferred" | "unknown";
  importance_confidence?: number;
  importance_evidence?: Array<{ kind: string; interpretation: string; source_text: string; confidence: number }>;
  family: string;
  weight: number;
  classification?: string;
  concept_group_id?: string | null;
  expression: HybridFitExpression;
  contextual_modifiers: Array<{ kind: string; source_text: string; scope: string | null; confidence: number }>;
}

export interface HybridFitExpression {
  kind: "leaf" | "all" | "any" | "examples";
  id: string;
  concept?: { name: string; canonical_id: string | null; family: string | null; source_text: string | null; confidence: number };
  expectation?: { kind: string; qualifier: string | null; source_text: string | null; confidence: number };
  modifiers?: { optional: boolean; list_semantics: string; scope: string | null };
  children?: HybridFitExpression[];
  subject?: HybridFitExpression;
  examples?: HybridFitExpression[];
  min_supporting_examples?: number;
  source_start?: number | null;
  source_end?: number | null;
}

export interface HybridFitAgentAssessment {
  leaf_id: string;
  status: HybridFitEvidenceStatus;
  reason: string;
  citations: HybridFitCVLocation[];
}

export interface HybridFitEffectiveLeafAssessment {
  leaf_id: string;
  agent_status: HybridFitEvidenceStatus;
  status: HybridFitEvidenceStatus;
  effective_status: HybridFitEvidenceStatus;
  reason: string;
  citations: HybridFitCVLocation[];
  deterministic_constraints: HybridFitConstraintEvidence[];
}

export interface HybridFitExpressionEvaluation {
  node_id: string;
  status: HybridFitEvidenceStatus;
  optional: boolean;
  mandatory_total: number;
  mandatory_supported: number;
  evidence_ids: string[];
  children: HybridFitExpressionEvaluation[];
  uncertainty_reason?: string | null;
  uncertainty_detail?: string | null;
}

export interface HybridFitAnalysisRequirement {
  requirement_id: string;
  status: HybridFitEvidenceStatus;
  expression: HybridFitExpressionEvaluation;
  uncertainty_reason?: string | null;
  uncertainty_detail?: string | null;
}

export interface HybridFitReportInput {
  version: "hybrid-fit-v1";
  context_hash: string;
  inventory_complete: boolean;
  requirements: HybridFitRequirement[];
  baseline_dispositions: Array<{
    baseline_requirement_id: string;
    disposition: "retained" | "replaced" | "excluded";
    reason: string;
    replacement_id?: string | null;
  }>;
  additions: Array<{ requirement_id: string; reason: string }>;
  assessments: HybridFitAgentAssessment[];
  reviewed_requirement_ids: string[];
}

export interface HybridFitScoreSummary {
  status: "available" | "insufficient_scorable_evidence" | "unavailable";
  job_fit: number | null;
  scorable_fraction: number;
  classified_fraction: number | null;
  evidence_scorable_fraction: number | null;
  classification_warning_code: "low_requirement_classification_coverage" | null;
  qualification_fit: { score: number | null; scorable_fraction: number; scorable_weight: number; total_weight: number; requirement_count: number };
  responsibility_alignment: { score: number | null; scorable_fraction: number; scorable_weight: number; total_weight: number; requirement_count: number };
  preferred_fit: { score: number | null; scorable_fraction: number; scorable_weight: number; total_weight: number; requirement_count: number };
  unclassified_requirement_count: number;
  supported_requirement_count: number | null;
  partial_requirement_count: number | null;
  not_evidenced_requirement_count: number | null;
  conflicting_requirement_count: number | null;
  unverifiable_requirement_count: number | null;
  unverifiable_component_count: number | null;
  supported_count: number;
  partial_count: number;
  not_evidenced_count: number;
  conflicting_count: number;
  unverifiable_count: number;
  required_constraint_conflicts: number;
}

export interface HybridFitCanonicalReport {
  version: "hybrid-fit-v1";
  context_hash: string;
  status: "complete" | "partial";
  inventory_complete: boolean;
  score_available: boolean;
  job_fit: number | null;
  summary: HybridFitScoreSummary;
  score: HybridFitScoreSummary;
  analysis: {
    status: "evaluated" | "not_evaluated" | "failed";
    requirements: HybridFitAnalysisRequirement[];
    evidence: Array<{
      id: string;
      locations: HybridFitCVLocation[];
      concept_status: HybridFitEvidenceStatus;
      expectation_status: HybridFitEvidenceStatus;
      constraints: Array<{ constraint_id: string; status: HybridFitEvidenceStatus; evidence_text: string | null; observation: string | null }>;
      confidence: number;
      method: string;
      strength: string;
    }>;
  };
  agent_assessments: HybridFitAgentAssessment[];
  effective_leaf_assessments: HybridFitEffectiveLeafAssessment[];
  assessment_source: "manual_agent";
  report: HybridFitReportInput;
  canonical_report: HybridFitReportInput;
  diagnostics: string[];
}

export interface HybridFitStatusResponse {
  status: HybridFitStatus;
  report_status: HybridFitReportStatus;
  report: HybridFitCanonicalReport | null;
  session: HybridFitSessionSummary | null;
}

export interface HybridFitSessionStatusResponse {
  session_id: string;
  application_id: string;
  status: HybridFitSessionState;
  report_status: HybridFitReportStatus;
  expires_at: string;
  created_at: string;
  submitted_at: string | null;
  report: HybridFitCanonicalReport | null;
}
