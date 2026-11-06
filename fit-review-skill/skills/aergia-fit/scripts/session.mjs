#!/usr/bin/env node

import { chmod, mkdir, readFile, rename, unlink, writeFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { StringDecoder } from "node:string_decoder";
import { isAbsolute, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import readline from "node:readline";

const REPORT_KEYS = [
  "version",
  "context_hash",
  "inventory_complete",
  "requirements",
  "baseline_dispositions",
  "additions",
  "assessments",
  "reviewed_requirement_ids",
];
const STATUSES = new Set(["supported", "partial", "not_evidenced", "conflicting", "unverifiable"]);
const DISPOSITIONS = new Set(["retained", "replaced", "excluded"]);
const LOCATION_KEYS = ["section_id", "section_type", "entry_id", "field_path", "excerpt"];

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === "--session" || argument === "--workspace") {
      const value = argv[index + 1];
      if (!value) throw new Error(`${argument} requires a value`);
      args[argument.slice(2)] = value;
      index += 1;
    } else if (argument === "--help" || argument === "-h") {
      return { help: true };
    } else {
      throw new Error(`Unknown option: ${argument}`);
    }
  }
  if (!args.session || !args.workspace) throw new Error("Usage: session.mjs --session URL --workspace PATH");
  return args;
}

function isLoopback(hostname) {
  const host = hostname.toLowerCase().replace(/^\[|\]$/g, "");
  return host === "localhost"
    || host.endsWith(".localhost")
    || host === "::1"
    || /^127(?:\.\d{1,3}){3}$/.test(host);
}

export function parseSessionUrl(value) {
  let sessionUrl;
  try {
    sessionUrl = new URL(value);
  } catch {
    throw new Error("The Aergia fit session URL is invalid");
  }
  if (
    !["http:", "https:"].includes(sessionUrl.protocol)
    || !sessionUrl.hostname
    || sessionUrl.username
    || sessionUrl.password
    || sessionUrl.hash
  ) throw new Error("The Aergia fit session URL must be a safe HTTP(S) link");
  if (sessionUrl.protocol === "http:" && !isLoopback(sessionUrl.hostname)) {
    throw new Error("Remote Aergia fit sessions must use HTTPS");
  }
  if ([...sessionUrl.searchParams.keys()].some((key) => key.toLowerCase() === "code")) {
    throw new Error("The session URL must not contain a one-time code");
  }
  const match = /^\/agent\/fit\/([^/]+)\/?$/.exec(sessionUrl.pathname);
  if (!match) throw new Error("The URL is not an Aergia manual fit session link");
  let sessionId;
  try {
    sessionId = decodeURIComponent(match[1]);
  } catch {
    throw new Error("The URL is not an Aergia manual fit session link");
  }
  if (!sessionId.trim() || sessionId.includes("/") || sessionId === "." || sessionId === "..") {
    throw new Error("The Aergia fit session ID is invalid");
  }
  return { origin: sessionUrl.origin, sessionId };
}

function safeJsonBody(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : {};
}

async function requestJson(fetchImpl, origin, path, options = {}) {
  let response;
  try {
    response = await fetchImpl(new URL(path, origin), {
      redirect: "error",
      signal: AbortSignal.timeout(30_000),
      ...options,
    });
  } catch {
    throw new Error("The Aergia server could not be reached");
  }
  if (!response.ok) {
    let body = {};
    try { body = safeJsonBody(await response.json()); } catch { /* Do not echo arbitrary response bodies. */ }
    if (response.status === 422) throw new Error(formatValidationDiagnostics(body));
    if ([401, 403, 410].includes(response.status)) {
      throw new Error("The session code or scoped access expired. Start a fresh review from Aergia.");
    }
    if (response.status === 409) {
      throw new Error("The saved job or CV changed, or this session has already been submitted. Start a fresh review from Aergia.");
    }
    throw new Error(`The Aergia server rejected the request (HTTP ${response.status})`);
  }
  try {
    return safeJsonBody(await response.json());
  } catch {
    throw new Error("The Aergia server returned an invalid response");
  }
}

const VALIDATION_MESSAGES = {
  missing: "required value is missing",
  extra_forbidden: "field is not in the report schema",
  string_type: "value must be text",
  string_too_short: "text is too short",
  string_too_long: "text is too long",
  string_pattern_mismatch: "text does not match the required format",
  bool_type: "value must be true or false",
  int_type: "value must be an integer",
  float_type: "value must be a number",
  list_type: "value must be a list",
  dict_type: "value must be an object",
  literal_error: "value is not one of the accepted choices",
  value_error: "value failed a report rule",
};

export function formatValidationDiagnostics(body) {
  const detail = safeObject(body.detail);
  const errors = Array.isArray(detail?.errors) ? detail.errors : [];
  const lines = errors.slice(0, 10).flatMap((raw) => {
    const item = safeObject(raw);
    if (!item) return [];
    const location = Array.isArray(item.loc)
      ? item.loc.slice(0, 10).filter((part) => part !== "body").map((part) => {
        if (typeof part === "number") return `[${part}]`;
        if (typeof part !== "string") return "";
        return /^[A-Za-z0-9_-]{1,80}$/.test(part) ? part : "";
      }).filter(Boolean).join(".").replaceAll(".[", "[")
      : "report";
    const type = typeof item.type === "string" && /^[A-Za-z0-9_.-]{1,80}$/.test(item.type) ? item.type : "value_error";
    return [`${location || "report"}: ${VALIDATION_MESSAGES[type] ?? "value failed a report rule"}`];
  });
  if (lines.length === 0) return "The report did not match Aergia's schema. Check its required fields and try again.";
  return `Report needs corrections:\n${lines.join("\n")}${errors.length > lines.length ? `\nAnd ${errors.length - lines.length} more validation item(s).` : ""}`;
}

function safeObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

function previousReportTemplate(previousReport) {
  const previous = safeObject(previousReport);
  if (!previous || previous.version !== "hybrid-fit-v1") return null;
  return previous;
}

export function buildReportTemplate(context, previousReport = null) {
  const serverTemplate = safeObject(context.template);
  const previous = previousReportTemplate(previousReport);
  return {
    version: "hybrid-fit-v1",
    context_hash: context.context_hash,
    inventory_complete: serverTemplate?.inventory_complete === true,
    requirements: Array.isArray(serverTemplate?.requirements) ? clone(serverTemplate.requirements) : clone(previous?.requirements ?? []),
    baseline_dispositions: Array.isArray(serverTemplate?.baseline_dispositions) ? clone(serverTemplate.baseline_dispositions) : [],
    additions: Array.isArray(serverTemplate?.additions) ? clone(serverTemplate.additions) : [],
    assessments: Array.isArray(serverTemplate?.assessments) ? clone(serverTemplate.assessments) : [],
    reviewed_requirement_ids: Array.isArray(serverTemplate?.reviewed_requirement_ids) ? clone(serverTemplate.reviewed_requirement_ids) : [],
  };
}

function pathWithin(root, path) {
  const resolved = resolve(root, path);
  const fromRoot = relative(root, resolved);
  return !isAbsolute(fromRoot) && fromRoot !== ".." && !fromRoot.startsWith(`..${process.platform === "win32" ? "\\" : "/"}`);
}

async function writeLocalJson(path, value) {
  const temporary = `${path}.${randomUUID()}.tmp`;
  await writeFile(temporary, `${JSON.stringify(value, null, 2)}\n`, { encoding: "utf8", mode: 0o600, flag: "wx" });
  await rename(temporary, path);
  await chmod(path, 0o600);
}

async function readJsonIfPresent(path) {
  try {
    return JSON.parse(await readFile(path, "utf8"));
  } catch (error) {
    if (error?.code === "ENOENT") return null;
    if (error instanceof SyntaxError) return null;
    throw error;
  }
}

export function formatSessionSummary(context, workspace, hadPreviousReport) {
  const requirements = context.requirements;
  const fields = context.fields;
  const delta = safeObject(context.delta);
  const changeCount = delta
    ? ["added_fields", "removed_fields", "changed_fields", "reordered_fields"].reduce((total, key) => {
      const value = delta[key];
      return total + (Array.isArray(value) ? value.length : 0);
    }, 0)
    : 0;
  const categories = delta
    ? ["added_fields", "removed_fields", "changed_fields", "reordered_fields"].filter((key) => Array.isArray(delta[key]) && delta[key].length > 0).length
    : 0;
  return [
    "Aergia hybrid fit session is ready.",
    `Context hash: ${context.context_hash}`,
    `Baseline requirements: ${Array.isArray(requirements) ? requirements.length : 0}`,
    `Frozen CV text locations: ${Array.isArray(fields) ? fields.length : 0}`,
    `Delta available: ${delta ? "yes" : "no"}`,
    `Prior report template: ${hadPreviousReport ? "loaded for refresh" : "not found"}`,
    `Read the frozen package: ${resolve(workspace, "evidence/context.json")}`,
    delta ? `Review field changes: ${resolve(workspace, "evidence/delta.json")} (${changeCount} field changes across ${categories} categories)` : "",
    `Complete the report: ${resolve(workspace, "output/report-template.json")}`,
    delta?.requires_assessment_review ? "The delta requires review of every affected requirement before completion." : "",
    "Submit when ready with: SUBMIT output/report.json",
    "The scoped capability stays in this running process and is not saved.",
  ].filter(Boolean).join("\n");
}

export async function prepareSession(sessionUrl, code, workspace, fetchImpl = fetch) {
  const { origin, sessionId } = parseSessionUrl(sessionUrl);
  if (typeof code !== "string" || code.trim().length < 16 || code.trim().length > 128) {
    throw new Error("The one-time session code is invalid");
  }
  const root = resolve(workspace);
  const evidenceDir = resolve(root, "evidence");
  const outputDir = resolve(root, "output");
  await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
  await mkdir(outputDir, { recursive: true, mode: 0o700 });

  const exchange = await requestJson(fetchImpl, origin, "/api/v1/hybrid-fit/exchange", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, code: code.trim() }),
  });
  if (
    exchange.session_id !== sessionId
    || typeof exchange.capability !== "string"
    || exchange.capability.length < 16
    || typeof exchange.context_hash !== "string"
    || !exchange.context_hash
  ) throw new Error("The Aergia server returned an invalid session exchange");

  const context = await requestJson(fetchImpl, origin, "/api/v1/hybrid-fit/context", {
    headers: { Authorization: `Bearer ${exchange.capability}` },
  });
  if (context.context_hash !== exchange.context_hash) {
    throw new Error("The frozen context does not match this session. Start a fresh session from Aergia.");
  }
  const priorPath = resolve(outputDir, "report.json");
  const previous = await readJsonIfPresent(priorPath);
  const contextPath = resolve(evidenceDir, "context.json");
  const deltaPath = resolve(evidenceDir, "delta.json");
  const templatePath = resolve(outputDir, "report-template.json");
  await writeLocalJson(contextPath, context);
  await writeLocalJson(templatePath, buildReportTemplate(context, previous));
  if (context.delta !== null && context.delta !== undefined) await writeLocalJson(deltaPath, context.delta);
  else await unlink(deltaPath).catch((error) => {
    if (error?.code !== "ENOENT") throw error;
  });
  return {
    origin,
    sessionId,
    contextHash: exchange.context_hash,
    capability: exchange.capability,
    workspace: root,
    contextPath,
    templatePath,
    hadPreviousReport: Boolean(previousReportTemplate(previous)),
    context,
  };
}

function plainRecord(value, label) {
  const object = safeObject(value);
  if (!object) throw new Error(`${label} must be an object`);
  return object;
}

function requiredText(value, label) {
  if (typeof value !== "string" || !value.trim()) throw new Error(`${label} is required`);
  return value;
}

function validateRequirement(value, index) {
  const requirement = plainRecord(value, `requirements[${index}]`);
  requiredText(requirement.id, `requirements[${index}].id`);
  if (!safeObject(requirement.source)) throw new Error(`requirements[${index}].source is required`);
  if (!safeObject(requirement.expression)) throw new Error(`requirements[${index}].expression is required`);
  if (!Array.isArray(requirement.contextual_modifiers)) throw new Error(`requirements[${index}].contextual_modifiers must be a list`);
  if (!Number.isFinite(requirement.weight)) throw new Error(`requirements[${index}].weight must be a number`);
  if (!["required", "preferred", "unknown"].includes(requirement.importance)) {
    throw new Error(`requirements[${index}].importance is invalid`);
  }
  return clone(requirement);
}

function projectCitation(value, index) {
  const citation = plainRecord(value, `citations[${index}]`);
  const output = {};
  for (const key of LOCATION_KEYS) {
    if (key in citation) output[key] = citation[key];
  }
  requiredText(output.field_path, `citations[${index}].field_path`);
  requiredText(output.excerpt, `citations[${index}].excerpt`);
  return output;
}

export function validateReport(input, contextHash) {
  const report = plainRecord(input, "report");
  if (report.version !== "hybrid-fit-v1") throw new Error("report.version must be hybrid-fit-v1");
  if (report.context_hash !== contextHash) throw new Error("report.context_hash does not match the frozen session context");
  if (typeof report.inventory_complete !== "boolean") throw new Error("report.inventory_complete must be a boolean");
  for (const key of ["requirements", "baseline_dispositions", "additions", "assessments", "reviewed_requirement_ids"]) {
    if (!Array.isArray(report[key])) throw new Error(`report.${key} must be an array`);
  }
  if (report.reviewed_requirement_ids.some((id) => typeof id !== "string" || !id.trim())) {
    throw new Error("report.reviewed_requirement_ids must contain non-empty requirement IDs");
  }
  const requirements = report.requirements.map(validateRequirement);
  const baselineDispositions = report.baseline_dispositions.map((value, index) => {
    const item = plainRecord(value, `baseline_dispositions[${index}]`);
    if (!DISPOSITIONS.has(item.disposition)) throw new Error(`baseline_dispositions[${index}].disposition is invalid`);
    const output = {
      baseline_requirement_id: requiredText(item.baseline_requirement_id, `baseline_dispositions[${index}].baseline_requirement_id`),
      disposition: item.disposition,
      reason: requiredText(item.reason, `baseline_dispositions[${index}].reason`),
    };
    if (item.replacement_id !== undefined && item.replacement_id !== null) output.replacement_id = requiredText(item.replacement_id, `baseline_dispositions[${index}].replacement_id`);
    return output;
  });
  const additions = report.additions.map((value, index) => {
    const item = plainRecord(value, `additions[${index}]`);
    return {
      requirement_id: requiredText(item.requirement_id, `additions[${index}].requirement_id`),
      reason: requiredText(item.reason, `additions[${index}].reason`),
    };
  });
  const assessments = report.assessments.map((value, index) => {
    const item = plainRecord(value, `assessments[${index}]`);
    if (!STATUSES.has(item.status)) throw new Error(`assessments[${index}].status is invalid`);
    if (!Array.isArray(item.citations)) throw new Error(`assessments[${index}].citations must be an array`);
    return {
      leaf_id: requiredText(item.leaf_id, `assessments[${index}].leaf_id`),
      status: item.status,
      reason: requiredText(item.reason, `assessments[${index}].reason`),
      citations: item.citations.map(projectCitation),
    };
  });
  const output = {
    version: "hybrid-fit-v1",
    context_hash: contextHash,
    inventory_complete: report.inventory_complete,
    requirements,
    baseline_dispositions: baselineDispositions,
    additions,
    assessments,
    reviewed_requirement_ids: [...report.reviewed_requirement_ids],
  };
  return Object.fromEntries(REPORT_KEYS.map((key) => [key, output[key]]));
}

export async function submitReport(prepared, report, fetchImpl = fetch) {
  const payload = validateReport(report, prepared.contextHash);
  const result = await requestJson(fetchImpl, prepared.origin, "/api/v1/hybrid-fit/submit", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${prepared.capability}`,
    },
    body: JSON.stringify({ context_hash: prepared.contextHash, report: payload }),
  });
  return result;
}

async function readSecret(prompt) {
  const input = process.stdin;
  const interactive = Boolean(input.isTTY && typeof input.setRawMode === "function");
  const originalRawMode = Boolean(input.isRaw);
  const decoder = new StringDecoder("utf8");
  return new Promise((resolveCode, rejectCode) => {
    let value = "";
    let settled = false;
    const cleanup = () => {
      input.off("data", onData);
      input.off("end", onEnd);
      input.off("error", onError);
      process.off("SIGINT", onInterrupt);
      input.pause();
      if (interactive && Boolean(input.isRaw) !== originalRawMode) input.setRawMode(originalRawMode);
    };
    const finish = (error) => {
      if (settled) return;
      settled = true;
      try {
        cleanup();
      } catch {
        error ??= new Error("The terminal input mode could not be restored");
      }
      process.stderr.write("\n");
      if (error) rejectCode(error);
      else resolveCode(value.trim());
    };
    const onData = (chunk) => {
      const text = decoder.write(Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk)));
      for (const character of text) {
        if (character === "\u0003") return finish(new Error("Reading the one-time code was interrupted"));
        if (character === "\u0004" || character === "\n" || character === "\r") return finish();
        if (character === "\b" || character === "\u007f") value = Array.from(value).slice(0, -1).join("");
        else value += character;
      }
    };
    const onEnd = () => finish();
    const onError = () => finish(new Error("The one-time code could not be read from stdin"));
    const onInterrupt = () => finish(new Error("Reading the one-time code was interrupted"));
    try {
      if (interactive && !originalRawMode) input.setRawMode(true);
      process.stderr.write(prompt);
      input.on("data", onData);
      input.once("end", onEnd);
      input.once("error", onError);
      process.once("SIGINT", onInterrupt);
      input.resume();
    } catch {
      try { cleanup(); } catch { /* Keep the safe setup error. */ }
      rejectCode(new Error("The one-time code could not be read from stdin"));
    }
  });
}

async function submitFromWorkspace(prepared, relativePath) {
  const path = resolve(prepared.workspace, relativePath);
  if (!pathWithin(prepared.workspace, path)) throw new Error("Report path must stay inside the session workspace");
  const report = await readJsonIfPresent(path);
  if (!report) throw new Error("The report file could not be read as JSON");
  return submitReport(prepared, report);
}

async function runCommandLoop(prepared) {
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  process.stderr.write("Enter SUBMIT [relative-report-path] or EXIT.\n");
  for await (const line of rl) {
    const [command, path = "output/report.json"] = line.trim().split(/\s+/, 2);
    if (command.toUpperCase() === "EXIT") {
      prepared.capability = "";
      rl.close();
      return;
    }
    if (command.toUpperCase() !== "SUBMIT") {
      process.stderr.write("Use SUBMIT [relative-report-path] or EXIT.\n");
      continue;
    }
    try {
      const canonical = await submitFromWorkspace(prepared, path);
      await writeLocalJson(resolve(prepared.workspace, "output/canonical-report.json"), canonical);
      process.stdout.write("Manual hybrid fit report submitted. Canonical result saved in output/canonical-report.json.\n");
      prepared.capability = "";
      rl.close();
      return;
    } catch (error) {
      process.stderr.write(`${error instanceof Error ? error.message : "The report could not be submitted"}\n`);
    }
  }
  prepared.capability = "";
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.help) {
    process.stdout.write("Usage: session.mjs --session URL --workspace PATH\nEnter the one-time code at the hidden stdin prompt.\n");
    return;
  }
  const code = await readSecret("One-time session code: ");
  const prepared = await prepareSession(args.session, code, args.workspace);
  process.stdout.write(`${formatSessionSummary(prepared.context, prepared.workspace, prepared.hadPreviousReport)}\n`);
  await runCommandLoop(prepared);
}

const isMain = process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1]);
if (isMain) {
  main().catch((error) => {
    process.stderr.write(`${error instanceof Error ? error.message : "The Aergia fit session failed"}\n`);
    process.exitCode = 1;
  });
}
