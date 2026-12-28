import type { ReactNode } from "react";
import type { Version } from "./router";
import {
  ApiFailure,
  type Agent,
  type Attempt,
  type ChargeSheet,
  type ExecutionStatus,
  type RunStatus,
} from "./api";

export function formatTime(value: string | null): string {
  return value === null ? "Not recorded" : `${value.slice(0, 10)} ${value.slice(11, 19)} UTC`;
}

export function duration(attempt: Attempt): string {
  if (attempt.started_at === null || attempt.completed_at === null) return "Not recorded";
  const ms = Date.parse(attempt.completed_at) - Date.parse(attempt.started_at);
  return `${Math.round(ms / 1000)} seconds`;
}

export const sideLabel = (agent: { side?: string; framework?: string }) =>
  agent.side === "defence" ? "Defence"
  : agent.side === "prosecution" ? "Prosecution"
  : (agent.framework ?? "");

/** What sets the two versions apart. Nothing else differs between them. */
export const VERSIONS: Record<Version, { short: string; long: string }> = {
  1: { short: "One LLM", long: "The same LLM plays all seven agents." },
  2: { short: "Seven LLMs", long: "A different LLM plays each of the seven agents." },
};

/** The model of the latest attempt, or nothing if the agent never started. */
export function ModelLine({ agent }: { agent: Agent }) {
  const model = agent.attempts.at(-1)?.model_id;
  return model ? <p className="quiet model">Played by <code>{model}</code></p> : null;
}

const MARKS: Record<ExecutionStatus | RunStatus, [mark: string, tone: string]> = {
  PENDING: ["○", "idle"],
  CREATED: ["○", "idle"],
  RUNNING: ["◐", "active"],
  ADVOCATES_RUNNING: ["◐", "active"],
  JUDGES_RUNNING: ["◐", "active"],
  COMPLETED: ["✓", "good"],
  INCOMPLETE: ["!", "warn"],
  INTERRUPTED: ["!", "warn"],
  FAILED: ["✕", "bad"],
  TIMED_OUT: ["✕", "bad"],
  INVALID_OUTPUT: ["✕", "bad"],
};

export function Status({ value }: { value: ExecutionStatus | RunStatus }) {
  const [mark, tone] = MARKS[value];
  return (
    <span className={`status ${tone}`}>
      <span aria-hidden="true">{mark}</span> {value.replaceAll("_", " ")}
    </span>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "good" | "warn" | "bad"; children: ReactNode }) {
  return <div className={`notice ${tone}`}>{children}</div>;
}

/** Shows loading, connection and error states; nothing once data is up to date. */
export function LoadState({ resource, what }: {
  resource: { data: unknown; failure: ApiFailure | null; connecting: boolean };
  what: string;
}) {
  let content: ReactNode = null;
  if (resource.connecting) {
    content = (
      <Notice tone="warn">
        <strong>Connecting to the backend.</strong> It may be starting up. This page keeps
        trying{resource.data === null ? "." : ", and shows the last results it received."}
      </Notice>
    );
  } else if (resource.failure) {
    content = (
      <Notice tone="bad">
        <strong>Could not load {what}.</strong> {resource.failure.message}
      </Notice>
    );
  } else if (resource.data === null) content = <p className="quiet">Loading {what}…</p>;
  return <div role="status">{content}</div>;
}

export function Facts({ items }: { items: [label: string, value: ReactNode][] }) {
  return (
    <dl className="facts">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ChargeSheetPanel({ sheet, verdicts }: { sheet: ChargeSheet; verdicts?: string[] }) {
  return (
    <section className="panel" aria-labelledby="charge-sheet">
      <h2 id="charge-sheet">Charge sheet</h2>
      <Facts
        items={[
          ["Case", sheet.case_id],
          ["Defendant", sheet.defendant],
          ["Deceased", sheet.deceased],
          ["Decision under review", sheet.decision],
          ["Question", sheet.question],
          ["Evidence boundary", sheet.evidence_boundary],
          ...(verdicts ? [["Allowed verdicts", verdicts.join(" or ")] as [string, ReactNode]] : []),
        ]}
      />
      <p className="quiet">
        Real-world criminal law, the novels, interviews and fan theories are outside the
        evidence.
      </p>
      {sheet.notes && (
        <>
          <h3>Notes on this run</h3>
          <p className="prose">{sheet.notes}</p>
          <p className="quiet">Kept for the record only. The agents never see notes.</p>
        </>
      )}
    </section>
  );
}

const PLAIN_STATUS: Record<Exclude<ExecutionStatus, "COMPLETED">, string> = {
  PENDING: "This agent has not started.",
  RUNNING: "This agent is working now.",
  FAILED: "This execution failed, so there is no result.",
  TIMED_OUT: "This execution took too long and was stopped, so there is no result.",
  INVALID_OUTPUT: "The response did not pass validation, so it is not used as a result.",
};

/** The validated output of the latest attempt, or null. An unsuccessful one has none. */
export function resultOf<T>(agent: Agent): T | null {
  const latest = agent.attempts.at(-1);
  return latest?.execution_status === "COMPLETED" ? (latest.validated_output as T | null) : null;
}

/** Retrying one agent by hand. ``busy`` is the agent whose request is being sent. */
export interface RetryControl {
  enabled: boolean;
  busy: string | null;
  retry: (agentId: string) => void;
}

/** Explains why an agent has no result. Never shown as an argument or a verdict. */
export function NoResult({ agent, auditHref, control }: {
  agent: Agent;
  auditHref: string;
  control: RetryControl;
}) {
  const latest = agent.attempts.at(-1);
  if (agent.current_status === "COMPLETED") return null;
  const stopped = !["PENDING", "RUNNING"].includes(agent.current_status);
  return (
    <div className="no-result">
      <p>
        <strong>{PLAIN_STATUS[agent.current_status]}</strong>
      </p>
      {latest?.error_code && (
        <p>
          {latest.safe_error_message} <code>{latest.error_code}</code>
        </p>
      )}
      {agent.retry_eligible && control.enabled && (
        <>
          <button
            type="button"
            disabled={control.busy !== null}
            onClick={() => control.retry(agent.agent_id)}
          >
            {control.busy === agent.agent_id
              ? "Sending…"
              : `${agent.next_attempt_number === 1 ? "Start" : "Retry"} ${agent.name}`}
          </button>
          <p>
            {agent.next_attempt_number === 1
              ? "This is its first attempt. One retry remains after it."
              : "This is its second and last attempt in this run."}
          </p>
        </>
      )}
      {agent.retry_eligible && !control.enabled && (
        <p>
          The backend would accept attempt {agent.next_attempt_number} for this agent, but
          starting agents is switched off on this site.
        </p>
      )}
      {stopped && agent.attempt_count >= 2 && (
        <p>Both attempts are used. This agent needs a new run.</p>
      )}
      {stopped && <a href={auditHref}>See the audit trail</a>}
    </div>
  );
}
