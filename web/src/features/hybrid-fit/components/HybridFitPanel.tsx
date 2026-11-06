import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, RefreshCw } from "lucide-react";
import { createHybridFitSession, getHybridFit, getHybridFitSessionStatus } from "../api/hybridFit";
import {
  hybridFitDispositionLabel,
  hybridFitEvidenceStatusLabel,
  hybridFitJobFit,
  hybridFitReportStatusLabel,
  hybridFitRequirementViews,
  hybridFitStatusLabel,
} from "../domain/hybridFitPresentation";
import type { HybridFitSessionCreateResponse, HybridFitStatusResponse } from "../types";
import { safeExternalUrl } from "@/shared/security/safeUrl";

export interface HybridFitPanelProps {
  applicationId: string;
  inputRevision: string;
  originalScannerScore: number | null;
  canStart?: boolean;
  compact?: boolean;
}

function displayScore(value: number | null): string {
  return value === null ? "not available" : `${Math.round(value * 100)}%`;
}

function evidenceTone(status: string): string {
  if (status === "supported") return "border-app-primary/30 bg-app-primary-soft text-app-primary";
  if (status === "partial") return "border-app-warning/30 bg-app-warning-soft text-app-warning";
  if (status === "conflicting") return "border-app-danger/30 bg-app-danger-soft text-app-danger";
  return "border-app-rule bg-app-canvas text-app-ink-3";
}

export default function HybridFitPanel({
  applicationId,
  inputRevision,
  originalScannerScore,
  canStart = true,
  compact = false,
}: HybridFitPanelProps) {
  const [status, setStatus] = useState<HybridFitStatusResponse | null>(null);
  const [createdSession, setCreatedSession] = useState<HybridFitSessionCreateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latestRequest = useRef(0);
  const routeGeneration = useRef(0);

  useEffect(() => {
    const generation = routeGeneration.current + 1;
    routeGeneration.current = generation;
    latestRequest.current += 1;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- clear the previous application's session before resolving the new route resource
    setStatus(null);
    setCreatedSession(null);
    setCopied(false);
    setStarting(false);
    setLoading(true);
    setError(null);
    return () => {
      if (routeGeneration.current === generation) routeGeneration.current += 1;
    };
  }, [applicationId]);

  const refreshStatus = useCallback(async () => {
    const generation = routeGeneration.current;
    const requestId = ++latestRequest.current;
    setLoading(true);
    setError(null);
    try {
      const result = await getHybridFit(applicationId);
      if (generation === routeGeneration.current && requestId === latestRequest.current) setStatus(result);
    } catch {
      if (generation === routeGeneration.current && requestId === latestRequest.current) setError("Unable to load the manual review status. Try refreshing it.");
    } finally {
      if (generation === routeGeneration.current && requestId === latestRequest.current) setLoading(false);
    }
  }, [applicationId]);

  useEffect(() => {
    setStatus(null);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mark the previous saved input result unavailable while its replacement is loading
    setLoading(true);
    void refreshStatus();
  }, [inputRevision, refreshStatus]);

  useEffect(() => {
    const activeSession = status?.status === "pending" ? status.session : null;
    if (!activeSession || !["created", "exchanged"].includes(activeSession.status)) return;
    const generation = routeGeneration.current;
    let cancelled = false;
    let timer: number | undefined;
    let shouldPollAgain = true;
    const poll = async () => {
      try {
        const session = await getHybridFitSessionStatus(activeSession.session_id);
        if (cancelled || generation !== routeGeneration.current || session.session_id !== activeSession.session_id || session.application_id !== applicationId) return;
        const sessionIsActive = session.status === "created" || session.status === "exchanged";
        if (sessionIsActive) {
          setStatus((current) => {
            if (!current || current.session?.session_id !== activeSession.session_id) return current;
            return {
              ...current,
              status: "pending",
              session: {
                session_id: session.session_id,
                status: session.status,
                expires_at: session.expires_at,
                created_at: session.created_at,
                submitted_at: session.submitted_at,
              },
            };
          });
        } else {
          shouldPollAgain = false;
          await refreshStatus();
        }
      } catch {
        // Keep the last known result visible and retry at the next interval.
      } finally {
        if (!cancelled && shouldPollAgain) timer = window.setTimeout(() => { void poll(); }, 5000);
      }
    };
    timer = window.setTimeout(() => { void poll(); }, 5000);
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [applicationId, refreshStatus, status?.session?.session_id, status?.status]);

  const startReview = async () => {
    if (!canStart || starting) return;
    const generation = routeGeneration.current;
    const targetApplicationId = applicationId;
    setStarting(true);
    setError(null);
    setCopied(false);
    setCreatedSession(null);
    try {
      const created = await createHybridFitSession(targetApplicationId);
      if (generation !== routeGeneration.current) return;
      setCreatedSession(created);
      await refreshStatus();
    } catch {
      if (generation === routeGeneration.current) setError("Unable to prepare the manual review. Check that this application has a saved CV and job description, then try again.");
    } finally {
      if (generation === routeGeneration.current) setStarting(false);
    }
  };

  const copySetup = async () => {
    if (!createdSession?.code) return;
    const sessionUrl = safeExternalUrl(createdSession.session_url);
    if (!sessionUrl) {
      setError("The session link could not be validated. Start a new manual review from Aergia.");
      return;
    }
    const skillUrl = new URL("/api/v1/hybrid-fit/skill.zip", sessionUrl).toString();
    const prompt = [
      "Use the aergia-fit skill to review this Aergia manual hybrid fit session.",
      `Session URL: ${sessionUrl}`,
      `One-time code: ${createdSession.code}`,
      `Official skill bundle: ${skillUrl}`,
      "If the skill is missing or incompatible, ask me before downloading and installing this bundle in my agent's skills directory.",
      "Do not change the CV or replace the original scanner score.",
    ].join("\n");
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
    } catch {
      setError("Unable to copy the setup prompt. Copy the session link and one-time code while they remain visible.");
    }
  };

  const sectionClass = compact
    ? "border-b border-app-rule bg-app-canvas px-4 py-3"
    : "mt-4 rounded-lg border border-app-rule bg-app-surface p-5 shadow-sm";
  const safeCreatedUrl = createdSession ? safeExternalUrl(createdSession.session_url) : null;
  const active = status?.status === "pending";
  const disabledStart = !canStart || starting;
  const report = status?.report ?? null;
  const requirementViews = hybridFitRequirementViews(report);
  const jobFit = hybridFitJobFit(report);

  return (
    <section className={sectionClass} aria-labelledby="hybrid-fit-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="hybrid-fit-title" className="text-sm font-semibold uppercase tracking-wide text-app-ink-3">Manual hybrid fit</h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-app-ink-2">
            Optional review of scanner requirements against this saved job and CV. It leaves the original scanner result unchanged.
          </p>
        </div>
        <button
          type="button"
          onClick={() => { void startReview(); }}
          disabled={disabledStart}
          className="inline-flex items-center gap-2 rounded-md border border-app-primary-soft px-3 py-2 text-sm font-medium text-app-primary hover:bg-app-primary-soft disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${starting ? "animate-spin" : ""}`} aria-hidden="true" />
          {starting ? "Preparing…" : !status || status.report_status === "not_reviewed" ? "Start manual review" : "Start a new manual review"}
        </button>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-app-ink-3" aria-live="polite">
        <span>{loading ? "Loading review status…" : status ? hybridFitStatusLabel(status.status) : "Status unavailable"}</span>
        {status && <span>{hybridFitReportStatusLabel(status.report_status)}</span>}
        <span>Original scanner Job Fit: {displayScore(originalScannerScore)}</span>
      </div>
      {!canStart && <p className="mt-2 text-xs text-app-warning">Save changes before starting a review.</p>}
      {active && status?.session && <p className="mt-2 text-xs text-app-ink-3">Session {status.session.session_id} is active until {new Date(status.session.expires_at).toLocaleString()}. Starting a new session replaces it.</p>}
      {error && !status && <button type="button" onClick={() => { void refreshStatus(); }} disabled={loading} className="mt-2 text-xs font-medium text-app-primary underline underline-offset-2 disabled:opacity-50">{loading ? "Refreshing status…" : "Retry status"}</button>}

      {report && (
        <details className="mt-3 rounded-md border border-app-rule-soft bg-app-canvas px-3 py-2">
          <summary className="cursor-pointer text-xs font-semibold text-app-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-app-primary">View manual review details</summary>
          <div className="mt-3 space-y-4">
            <div className="rounded-md bg-app-primary-soft px-3 py-3">
              <p className="text-xs text-app-ink-3">Manual hybrid Job Fit</p>
              <p className="mt-1 text-xl font-semibold text-app-ink">{jobFit === null ? "Unavailable" : `${Math.round(jobFit * 100)}%`}</p>
              <p className="mt-1 text-xs text-app-ink-3">Original scanner Job Fit remains {displayScore(originalScannerScore)}.</p>
            </div>
            {report.diagnostics.length > 0 && <ul className="list-disc space-y-1 pl-5 text-xs leading-5 text-app-ink-2">{report.diagnostics.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul>}
            <div>
              <h3 className="text-xs font-semibold text-app-ink">Requirements and evidence</h3>
              <p className="mt-1 text-xs text-app-ink-3">Effective results include Aergia’s deterministic constraint checks. Missing CV evidence does not establish that a person lacks a capability.</p>
              <ul className="mt-2 space-y-2">
                {requirementViews.map((requirement) => (
                  <li key={requirement.id} className="rounded-md border border-app-rule-soft bg-app-surface px-3 py-2">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="text-xs font-medium leading-5 text-app-ink">{requirement.title}</p>
                      {requirement.effectiveStatus && <span className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-medium ${evidenceTone(requirement.effectiveStatus)}`}>Effective: {hybridFitEvidenceStatusLabel(requirement.effectiveStatus)}</span>}
                    </div>
                    {requirement.leaves.length > 0 && <ul className="mt-2 space-y-2">{requirement.leaves.map((leaf) => (
                      <li key={leaf.leafId} className="rounded bg-app-canvas px-2 py-2 text-xs leading-5 text-app-ink-2">
                        <p><span className="font-medium">Agent:</span> {hybridFitEvidenceStatusLabel(leaf.agentStatus)} · <span className="font-medium">Effective:</span> {hybridFitEvidenceStatusLabel(leaf.effectiveStatus)}</p>
                        <p className="mt-1">{leaf.reason}</p>
                        {leaf.citations.map((citation, index) => <blockquote key={`${citation.field_path}-${index}`} className="mt-2 border-l border-app-rule-strong pl-2 text-app-ink-3"><p>“{citation.excerpt}”</p><p className="mt-0.5">{citation.field_path}</p></blockquote>)}
                      </li>
                    ))}</ul>}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="text-xs font-semibold text-app-ink">Inventory corrections</h3>
              {report.report.baseline_dispositions.length === 0 && report.report.additions.length === 0
                ? <p className="mt-1 text-xs text-app-ink-3">No baseline changes or additional requirements were recorded.</p>
                : <ul className="mt-2 space-y-2">{report.report.baseline_dispositions.map((item) => <li key={item.baseline_requirement_id} className="rounded bg-app-surface px-3 py-2 text-xs leading-5"><span className="font-medium">{hybridFitDispositionLabel(item.disposition)} baseline {item.baseline_requirement_id}:</span> <span className="text-app-ink-2">{item.reason}</span></li>)}{report.report.additions.map((item) => <li key={item.requirement_id} className="rounded bg-app-surface px-3 py-2 text-xs leading-5"><span className="font-medium">Added {item.requirement_id}:</span> <span className="text-app-ink-2">{item.reason}</span></li>)}</ul>}
            </div>
          </div>
        </details>
      )}

      {createdSession && (
        <div className="mt-3 rounded-md bg-app-primary-soft px-3 py-3">
          <p className="text-sm font-medium text-app-ink">Session ready</p>
          <p className="mt-1 break-all text-xs text-app-ink-2">{createdSession.session_url}</p>
          {createdSession.code && <p className="mt-1 break-all text-xs text-app-ink-2">One-time code: {createdSession.code}</p>}
          <div className="mt-3 flex flex-wrap items-center gap-3">
            {safeCreatedUrl && <a href={safeCreatedUrl} target="_blank" rel="noreferrer" className="text-xs font-medium text-app-primary underline underline-offset-2">Open session page</a>}
            <button type="button" onClick={() => { void copySetup(); }} disabled={!createdSession.code} className="inline-flex items-center gap-1 rounded-md bg-app-primary px-3 py-2 text-xs font-medium text-white hover:bg-app-primary-hover disabled:opacity-60">
              {copied ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
              {copied ? "Prompt copied" : "Copy setup prompt"}
            </button>
            <a href="/api/v1/hybrid-fit/skill.zip" download className="text-xs font-medium text-app-primary underline underline-offset-2">Download aergia-fit skill</a>
          </div>
        </div>
      )}
      {error && <p role="alert" className="mt-3 rounded-md bg-app-danger-soft px-3 py-2 text-sm text-app-danger">{error}</p>}
    </section>
  );
}
