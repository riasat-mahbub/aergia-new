import type {
  HybridFitCanonicalReport,
  HybridFitEvidenceStatus,
  HybridFitReportInput,
  HybridFitStatus,
} from "../types";

export function hybridFitStatusLabel(status: HybridFitStatus): string {
  switch (status) {
    case "not_reviewed": return "Not reviewed";
    case "current": return "Current";
    case "stale": return "Out of date";
    case "pending": return "Review in progress";
  }
}

export function hybridFitReportStatusLabel(status: "not_reviewed" | "current" | "stale"): string {
  switch (status) {
    case "not_reviewed": return "No completed review";
    case "current": return "Review current for saved job and CV";
    case "stale": return "Previous review is out of date";
  }
}

export function hybridFitDispositionLabel(disposition: string): string {
  switch (disposition) {
    case "retained": return "Retained";
    case "replaced": return "Replaced";
    case "excluded": return "Excluded";
    default: return "Reviewed";
  }
}

export function hybridFitEvidenceStatusLabel(status: HybridFitEvidenceStatus): string {
  switch (status) {
    case "supported": return "Supported";
    case "partial": return "Partial";
    case "not_evidenced": return "Not shown";
    case "conflicting": return "Conflicting";
    case "unverifiable": return "Could not assess";
  }
}

export interface HybridFitLeafView {
  leafId: string;
  agentStatus: HybridFitEvidenceStatus;
  effectiveStatus: HybridFitEvidenceStatus;
  reason: string;
  citations: Array<{ section_type: string | null; field_path: string; excerpt: string }>;
  constraints: Array<{ constraint_id: string; status: HybridFitEvidenceStatus; evidence_text: string | null; observation: string | null }>;
}

export interface HybridFitRequirementView {
  id: string;
  title: string;
  effectiveStatus: HybridFitEvidenceStatus | null;
  leaves: HybridFitLeafView[];
}

function collectLeafIds(expression: HybridFitReportInput["requirements"][number]["expression"]): string[] {
  if (expression.kind === "leaf") return [expression.id];
  const ids = [
    ...(expression.children ?? []).flatMap(collectLeafIds),
    ...(expression.subject ? collectLeafIds(expression.subject) : []),
    ...(expression.examples ?? []).flatMap(collectLeafIds),
  ];
  return [...new Set(ids)];
}

export function hybridFitJobFit(report: HybridFitCanonicalReport | null): number | null {
  return report?.job_fit ?? null;
}

export function hybridFitRequirementViews(report: HybridFitCanonicalReport | null): HybridFitRequirementView[] {
  if (!report) return [];
  const agentByLeaf = new Map(report.agent_assessments.map((item) => [item.leaf_id, item]));
  const effectiveByLeaf = new Map(report.effective_leaf_assessments.map((item) => [item.leaf_id, item]));
  const requirementEvaluations = new Map(report.analysis.requirements.map((item) => [item.requirement_id, item]));

  return report.report.requirements.map((requirement) => ({
    id: requirement.id,
    title: requirement.source.original_text,
    effectiveStatus: requirementEvaluations.get(requirement.id)?.status ?? null,
    leaves: collectLeafIds(requirement.expression).flatMap((leafId) => {
      const agent = agentByLeaf.get(leafId);
      const effective = effectiveByLeaf.get(leafId);
      if (!agent || !effective) return [];
      return [{
        leafId,
        agentStatus: agent.status,
        effectiveStatus: effective.effective_status,
        reason: agent.reason,
        citations: effective.citations,
        constraints: effective.deterministic_constraints,
      }];
    }),
  }));
}
