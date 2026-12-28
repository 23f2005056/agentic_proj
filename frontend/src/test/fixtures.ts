// Placeholder data in the shape of API_CONTRACT.md section 7. None of it is a real result.
import type { Version } from "../router";
import type {
  Agent, AgentIdentity, Attempt, Audit, CaseRecord, ExecutionStatus, RunDetail, RunStatus,
} from "../api";

export const RUN_ID = "11111111-1111-4111-8111-111111111111";
export const CODE = "test-code";
const TIME = "2026-01-02T03:04:05.678901Z";

export const IDENTITIES: AgentIdentity[] = [
  { agent_id: "ADV-01", name: "Jon Snow", role: "defence_advocate", side: "defence" },
  { agent_id: "ADV-02", name: "Tyrion Lannister", role: "defence_advocate", side: "defence" },
  { agent_id: "ADV-03", name: "Daenerys Targaryen", role: "prosecution_advocate", side: "prosecution" },
  { agent_id: "ADV-04", name: "Grey Worm", role: "prosecution_advocate", side: "prosecution" },
  { agent_id: "JUD-01", name: "Judge A", role: "judge", framework: "Duty and Right (Kant-inspired)" },
  { agent_id: "JUD-02", name: "Judge B", role: "judge", framework: "Harm and Liberty (Mill-inspired)" },
  { agent_id: "JUD-03", name: "Judge C", role: "judge", framework: "Power and Responsibility (Arendt-inspired)" },
];

const sheet = {
  case_id: "TRB-JS-001",
  defendant: "Placeholder defendant",
  deceased: "Placeholder deceased",
  decision: "Placeholder decision.",
  question: "Placeholder question?",
  evidence_boundary: "Placeholder boundary",
};

export const caseRecord: CaseRecord = {
  ...sheet,
  title: "The Judgment of Jon Snow",
  allowed_verdicts: ["JUSTIFIED", "NOT JUSTIFIED"],
  central_questions: ["Urgency", "Necessity"],
  charge_sheet_template: { ...sheet, notes: "" },
  agents: IDENTITIES,
  versions: [
    { version: 1, models: Object.fromEntries(IDENTITIES.map((a) => [a.agent_id, "test/model"])) },
    { version: 2, models: Object.fromEntries(IDENTITIES.map((a) => [a.agent_id, `maker/${a.agent_id}`])) },
  ],
};

const VERDICTS: Record<string, "JUSTIFIED" | "NOT JUSTIFIED"> = {
  "JUD-01": "JUSTIFIED", "JUD-02": "NOT JUSTIFIED", "JUD-03": "NOT JUSTIFIED",
};

const output = (id: string): Attempt["validated_output"] =>
  id in VERDICTS
    ? {
        agent_id: id, verdict: VERDICTS[id]!, main_principle: `${id} principle`,
        reasons: [`${id} reason 1`, `${id} reason 2`], strongest_objection: `${id} objection`,
        response_to_objection: `${id} answer`, doubt: `${id} doubt`,
      }
    : {
        agent_id: id, position: `${id} position`,
        supporting_arguments: [`${id} point 1`, `${id} point 2`, `${id} point 3`],
        strongest_point_against: `${id} against`, response_to_opposing_point: `${id} answer`,
        doubt: `${id} doubt`, closing: `${id} closing`,
      };

const ERRORS: Partial<Record<ExecutionStatus, [string, string]>> = {
  FAILED: ["PROVIDER_ERROR", "The provider refused the request."],
  TIMED_OUT: ["TIMEOUT", "The provider request timed out."],
  INVALID_OUTPUT: ["SCHEMA_VALIDATION_FAILED", "The output failed validation."],
};

function attempt(id: string, number: number, status: ExecutionStatus, model: string): Attempt {
  const active = status === "PENDING" || status === "RUNNING";
  return {
    execution_id: `${id}-attempt-${number}`, attempt_number: number, execution_status: status,
    provider: "openrouter", model_id: model, prompt_version: "1.0.0",
    started_at: TIME, completed_at: active ? null : TIME,
    validation_status:
      status === "COMPLETED" ? "valid" : status === "INVALID_OUTPUT" ? "invalid" : null,
    validated_output: status === "COMPLETED" ? output(id) : null,
    error_code: ERRORS[status]?.[0] ?? null, safe_error_message: ERRORS[status]?.[1] ?? null,
  };
}

/** A run in which every agent completed, except those given another list of attempts. */
export function runDetail(
  status: RunStatus = "COMPLETED",
  attempts: Record<string, ExecutionStatus[]> = {},
  eligible: string[] = [],
  version: Version = 1,
): RunDetail {
  const agents: Agent[] = IDENTITIES.map((identity) => {
    const own = attempts[identity.agent_id] ?? ["COMPLETED"];
    const retry = eligible.includes(identity.agent_id);
    return {
      ...identity,
      current_status: own.at(-1) ?? "PENDING",
      attempt_count: own.length,
      retry_eligible: retry,
      next_attempt_number: retry ? own.length + 1 : null,
      attempts: own.map((s, index) => attempt(
        identity.agent_id, index + 1, s, version === 1 ? "test/model" : `maker/${identity.agent_id}`)),
    };
  });
  return {
    run: {
      run_id: RUN_ID, case_id: "TRB-JS-001", tribunal_version: version, run_status: status,
      charge_sheet: { ...sheet, notes: null }, retryable_agent_ids: eligible,
      created_at: TIME, updated_at: TIME, completed_at: status === "COMPLETED" ? TIME : null,
    },
    agents,
  };
}

export function auditOf(detail: RunDetail): Audit {
  return {
    run_id: RUN_ID, run_status: detail.run.run_status, charge_sheet: detail.run.charge_sheet,
    events: [
      { id: 1, execution_id: null, event_type: "RUN_CREATED", event_data: { case_id: "TRB-JS-001" }, created_at: TIME },
      {
        id: 2, execution_id: "ADV-01-attempt-1", event_type: "VALIDATION_FAILED",
        event_data: {
          agent_id: "ADV-01", attempt_number: 1,
          issues: [{ field: "closing", issue: "Must be at most 120 words." }],
        },
        created_at: TIME,
      },
    ],
    total: 2, limit: 500, offset: 0,
    executions: detail.agents.flatMap((agent) =>
      agent.attempts.map((item) => ({
        ...item,
        agent_id: agent.agent_id,
        agent_role: agent.role,
        stage: agent.role === "judge" ? ("JUDICIAL" as const) : ("ADVOCATE" as const),
        input_hash: `sha256:input-${item.execution_id}`,
        output_hash: item.validated_output ? `sha256:output-${item.execution_id}` : null,
        input_snapshot: {
          canonical_charge_sheet: sheet, evidence_rules: "Placeholder evidence rules",
          agent_profile_ref: agent.agent_id, output_schema: { type: "object" },
          ...(agent.role === "judge" && {
            advocate_inputs: [{ agent_id: "ADV-01", execution_id: "ADV-01-attempt-1", attempt_number: 1 }],
          }),
        },
      })),
    ),
  };
}
