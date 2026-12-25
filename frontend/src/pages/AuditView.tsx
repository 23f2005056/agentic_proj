import { useCallback } from "react";
import { isRunning, type Api, type Audit, type AuditExecution, type RunDetail } from "../api";
import { duration, Facts, formatTime, LoadState, Notice, Status } from "../components";
import { useResource } from "../useResource";

const shouldPoll = (audit: Audit) => isRunning(audit.run_status);

const EVENT_LABELS: Record<string, string> = {
  RUN_CREATED: "Run created",
  RUN_STATUS_CHANGED: "Run status changed",
  EXECUTION_STARTED: "Execution started",
  EXECUTION_COMPLETED: "Execution completed",
  EXECUTION_FAILED: "Execution failed",
  EXECUTION_TIMED_OUT: "Execution timed out",
  EXECUTION_INVALID_OUTPUT: "Execution returned invalid output",
  VALIDATION_PASSED: "Validation passed",
  VALIDATION_FAILED: "Validation failed",
  RETRY_REQUESTED: "Retry or start requested",
  RETRY_RECORDED: "New attempt recorded",
  RECONCILIATION_APPLIED: "Corrected after a backend restart",
};

export function AuditView({ api, detail, version }: {
  api: Api;
  detail: RunDetail;
  version: number;
}) {
  const runId = detail.run.run_id;
  const resource = useResource(
    useCallback((signal: AbortSignal) => api.getAudit(runId, signal), [api, runId, version]),
    shouldPoll,
  );
  const audit = resource.data;
  const names = new Map(detail.agents.map((agent) => [agent.agent_id, agent.name]));
  const nameOf = (id: string) => names.get(id) ?? id;

  return (
    <>
      <LoadState resource={resource} what="the audit trail" />
      {audit && (
        <>
          <section className="panel" aria-labelledby="executions">
            <h2 id="executions">Executions</h2>
            {audit.executions.length === 0 && <p>No agent has been executed in this run.</p>}
            {audit.executions.map((execution) => (
              <Execution key={execution.execution_id} execution={execution} nameOf={nameOf} />
            ))}
          </section>
          <section className="panel" aria-labelledby="events">
            <h2 id="events">Events in order</h2>
            {audit.total > audit.events.length && (
              <Notice tone="warn">
                Showing the first {audit.events.length} of {audit.total} events.
              </Notice>
            )}
            <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="events">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Time (UTC)</th>
                    <th scope="col">Event</th>
                    <th scope="col">Agent</th>
                    <th scope="col">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.events.map((event) => {
                    const { agent_id, ...rest } = event.event_data;
                    return (
                      <tr key={event.id}>
                        <td className="nowrap">{event.created_at.slice(11, 19)}</td>
                        <td>{EVENT_LABELS[event.event_type] ?? event.event_type}</td>
                        <td>{typeof agent_id === "string" ? nameOf(agent_id) : "Whole run"}</td>
                        <td><EventData data={rest} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function EventData({ data }: { data: Record<string, unknown> }) {
  return (
    <ul className="event-data">
      {Object.entries(data).map(([key, value]) => (
        <li key={key}>
          {key.replaceAll("_", " ")}:{" "}
          {typeof value === "object" ? JSON.stringify(value) : String(value)}
        </li>
      ))}
    </ul>
  );
}

function Execution({ execution, nameOf }: {
  execution: AuditExecution;
  nameOf: (id: string) => string;
}) {
  const input = execution.input_snapshot;
  return (
    <details>
      <summary>
        <strong>{nameOf(execution.agent_id)}</strong>
        <span>{execution.stage === "JUDICIAL" ? "Judge" : "Advocate"}</span>
        <span>{execution.attempt_number === 1 ? "Attempt 1" : "Attempt 2 (retry)"}</span>
        <Status value={execution.execution_status} />
      </summary>
      <Facts
        items={[
          ["Execution ID", <code>{execution.execution_id}</code>],
          ["Agent ID", execution.agent_id],
          ["Role", execution.agent_role.replaceAll("_", " ")],
          ["Started", formatTime(execution.started_at)],
          ["Finished", formatTime(execution.completed_at)],
          ["Duration", duration(execution)],
          ["Validation", execution.validation_status ?? "Not reached"],
          ["Provider", execution.provider],
          ["Model", execution.model_id],
          ["Prompt version", execution.prompt_version],
          ["Input hash", <code>{execution.input_hash}</code>],
          ["Output hash", execution.output_hash ? <code>{execution.output_hash}</code> : "No output"],
          ...(execution.error_code
            ? [["Error", `${execution.safe_error_message} (${execution.error_code})`] as [string, string]]
            : []),
        ]}
      />
      <details>
        <summary>Input given to the agent</summary>
        <p className="quiet">
          The exact prompt text stays in the database and is identified by the input hash.
        </p>
        {input.advocate_inputs && (
          <>
            <h3>Arguments received</h3>
            <ul>
              {input.advocate_inputs.map((item) => (
                <li key={item.execution_id}>
                  {nameOf(item.agent_id)}, attempt {item.attempt_number}: <code>{item.execution_id}</code>
                </li>
              ))}
            </ul>
          </>
        )}
        {input.evidence_rules && (
          <>
            <h3>Evidence rules</h3>
            <p className="prose">{input.evidence_rules}</p>
          </>
        )}
        <h3>Charge sheet, profile and output schema</h3>
        <pre tabIndex={0}>
          {JSON.stringify(
            {
              agent_profile_ref: input.agent_profile_ref,
              canonical_charge_sheet: input.canonical_charge_sheet,
              output_schema: input.output_schema,
            },
            null, 2,
          )}
        </pre>
      </details>
      <details>
        <summary>Validated output</summary>
        {execution.validated_output
          ? <pre tabIndex={0}>{JSON.stringify(execution.validated_output, null, 2)}</pre>
          : <p>This execution has no validated output.</p>}
      </details>
    </details>
  );
}
