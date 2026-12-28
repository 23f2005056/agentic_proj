// Types and client for the endpoints of API_CONTRACT.md sections 6 and 7. The backend
// serves the two POST routes for local execution only, and says so in its health answer.

import type { Version } from "./router";

export type RunStatus =
  | "CREATED" | "ADVOCATES_RUNNING" | "JUDGES_RUNNING"
  | "COMPLETED" | "INCOMPLETE" | "FAILED" | "INTERRUPTED";

export type ExecutionStatus =
  | "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "TIMED_OUT" | "INVALID_OUTPUT";

export interface ChargeSheet {
  case_id: string;
  defendant: string;
  deceased: string;
  decision: string;
  question: string;
  evidence_boundary: string;
  notes?: string | null;
}

export interface AgentIdentity {
  agent_id: string;
  name: string;
  role: string;
  side?: "defence" | "prosecution";
  framework?: string;
}

export interface CaseRecord extends ChargeSheet {
  title: string;
  allowed_verdicts: string[];
  central_questions: string[];
  charge_sheet_template: ChargeSheet;
  agents: AgentIdentity[];
  /** The model that a new run would use for each agent. */
  versions: { version: Version; models: Record<string, string> }[];
}

export interface AdvocateOutput {
  agent_id: string;
  position: string;
  supporting_arguments: string[];
  strongest_point_against: string;
  response_to_opposing_point: string;
  doubt: string;
  closing: string;
}

export interface JudgeOutput {
  agent_id: string;
  verdict: "JUSTIFIED" | "NOT JUSTIFIED";
  main_principle: string;
  reasons: string[];
  strongest_objection: string;
  response_to_objection: string;
  doubt: string;
}

export interface Attempt {
  execution_id: string;
  attempt_number: number;
  execution_status: ExecutionStatus;
  provider: string;
  model_id: string;
  prompt_version: string;
  started_at: string | null;
  completed_at: string | null;
  validation_status: "valid" | "invalid" | null;
  validated_output: AdvocateOutput | JudgeOutput | null;
  error_code: string | null;
  safe_error_message: string | null;
}

export interface Agent extends AgentIdentity {
  current_status: ExecutionStatus;
  attempt_count: number;
  retry_eligible: boolean;
  next_attempt_number: number | null;
  attempts: Attempt[];
}

export interface RunDetail {
  run: {
    run_id: string;
    case_id: string;
    tribunal_version: Version;
    run_status: RunStatus;
    charge_sheet: ChargeSheet;
    retryable_agent_ids: string[];
    created_at: string;
    updated_at: string;
    completed_at: string | null;
  };
  agents: Agent[];
}

export interface RunSummary {
  run_id: string;
  case_id: string;
  tribunal_version: Version;
  run_status: RunStatus;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  agent_summary: { total: number; completed: number; unsuccessful: number; attempts_total: number };
}

export interface RunList {
  runs: RunSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditEvent {
  id: number;
  execution_id: string | null;
  event_type: string;
  event_data: Record<string, unknown>;
  created_at: string;
}

export interface AuditExecution extends Attempt {
  agent_id: string;
  agent_role: string;
  stage: "ADVOCATE" | "JUDICIAL";
  input_hash: string;
  output_hash: string | null;
  input_snapshot: {
    canonical_charge_sheet?: ChargeSheet;
    evidence_rules?: string;
    agent_profile_ref?: string;
    output_schema?: unknown;
    advocate_inputs?: { agent_id: string; execution_id: string; attempt_number: number }[];
  };
}

export interface Audit {
  run_id: string;
  run_status: RunStatus;
  charge_sheet: ChargeSheet;
  events: AuditEvent[];
  total: number;
  limit: number;
  offset: number;
  executions: AuditExecution[];
}

export interface Health {
  status: string;
  database: string;
  /** Present and true only while this backend can start and retry agents. */
  local_execution?: true;
}

export interface StartedRun {
  run_id: string;
  run_status: RunStatus;
}

export const isRunning = (status: RunStatus) =>
  status === "CREATED" || status === "ADVOCATES_RUNNING" || status === "JUDGES_RUNNING";

export const isJudge = (agent: { role: string }) => agent.role === "judge";

/** "unreachable" means the backend did not answer; it says nothing about any agent. */
export type FailureKind =
  | "unreachable" | "unauthorized" | "not_found" | "conflict" | "limit" | "error";

export class ApiFailure extends Error {
  constructor(
    readonly kind: FailureKind,
    message: string,
    readonly details: Record<string, unknown>[] = [],
  ) {
    super(message);
  }
}

const KINDS: Record<number, FailureKind> = {
  401: "unauthorized", 404: "not_found", 409: "conflict", 429: "limit",
};

export type Load<T> = (signal: AbortSignal) => Promise<T>;

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");
const TIMEOUT_MS = 20_000;
export const CASE_ID = "TRB-JS-001";

/** The backend compares the header's raw bytes with the UTF-8 code. */
const headerValue = (code: string) => String.fromCharCode(...new TextEncoder().encode(code));

interface Options {
  signal: AbortSignal;
  code?: string;
  /** Sent as JSON. Its presence makes the request a POST. */
  post?: unknown;
  idempotencyKey?: string;
}

async function request<T>(path: string, options: Options): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.code !== undefined) headers["X-Tribunal-Access-Code"] = headerValue(options.code);
  if (options.post !== undefined) headers["Content-Type"] = "application/json";
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
  let response: Response;
  let body: any;
  try {
    response = await fetch(BASE + path, {
      headers,
      ...(options.post !== undefined && { method: "POST", body: JSON.stringify(options.post) }),
      signal: AbortSignal.any([options.signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
    const text = await response.text();
    try {
      body = JSON.parse(text);
    } catch {
      body = undefined;
    }
  } catch {
    throw new ApiFailure("unreachable", "The backend did not respond.");
  }
  if (response.ok && body !== undefined) return body as T;

  const message = body?.error?.message;
  if (typeof message !== "string") {
    // Without the contract's error envelope, a 5xx comes from a gateway in front.
    throw response.status >= 500
      ? new ApiFailure("unreachable", "The backend did not respond.")
      : new ApiFailure("error", "The server sent an unexpected response.");
  }
  throw new ApiFailure(KINDS[response.status] ?? "error", message, body.error.details);
}

export const loadCase: Load<CaseRecord> = (signal) => request(`/api/cases/${CASE_ID}`, { signal });
export const loadHealth: Load<Health> = (signal) => request("/api/health", { signal });

/** Protected requests. ``onDenied`` runs when the backend refuses the access code. */
export function createApi(code: string, onDenied: () => void) {
  const guarded = async <T>(path: string, signal: AbortSignal, options: Partial<Options> = {}) => {
    try {
      return await request<T>(path, { ...options, signal, code });
    } catch (failure) {
      if (failure instanceof ApiFailure && failure.kind === "unauthorized" && !signal.aborted) {
        onDenied();
      }
      throw failure;
    }
  };
  const run = (id: string) => `/api/runs/${encodeURIComponent(id)}`;
  return {
    /** Runs of one version, or of both. */
    listRuns: (limit: number, offset: number, signal: AbortSignal, version?: Version) =>
      guarded<RunList>(
        `/api/runs?limit=${limit}&offset=${offset}${version ? `&version=${version}` : ""}`, signal,
      ),
    getRun: (id: string, signal: AbortSignal) => guarded<RunDetail>(run(id), signal),
    getAudit: (id: string, signal: AbortSignal) =>
      guarded<Audit>(`${run(id)}/audit?limit=500`, signal),
    /** Repeating this with the same key returns the same run instead of a second one. */
    startRun: (version: Version, sheet: ChargeSheet, idempotencyKey: string, signal: AbortSignal) =>
      guarded<StartedRun>(`/api/cases/${CASE_ID}/run?version=${version}`, signal, {
        post: sheet, idempotencyKey,
      }),
    retryAgent: (id: string, agentId: string, signal: AbortSignal) =>
      guarded<unknown>(`${run(id)}/retry/${encodeURIComponent(agentId)}`, signal, { post: {} }),
  };
}

export type Api = ReturnType<typeof createApi>;
