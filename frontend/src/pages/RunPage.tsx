import { useCallback, useEffect, useRef, useState } from "react";
import { ApiFailure, isJudge, isRunning, type Agent, type Api, type RunDetail, type RunStatus } from "../api";
import {
  ChargeSheetPanel, Facts, formatTime, LoadState, ModelLine, NoResult, Notice, resultOf, sideLabel, Status,
  VERSIONS,
  type RetryControl,
} from "../components";
import { sectionHref, type Section } from "../router";
import { useResource } from "../useResource";
import { ArgumentsView } from "./ArgumentsView";
import { AuditView } from "./AuditView";
import { JudgmentsView } from "./JudgmentsView";

const HEADINGS: Record<Section, string> = {
  tribunal: "Proceedings",
  arguments: "Advocate arguments",
  judgments: "Three separate judgments",
  audit: "Audit trail",
};

const shouldPoll = (detail: RunDetail) => isRunning(detail.run.run_status);

/** Sends one retry at a time, then loads the run again whatever the answer was. */
function useRetry(api: Api, runId: string, enabled: boolean, reload: () => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null); // also blocks a double click
  useEffect(() => () => request.current?.abort(), []);

  const retry = async (agentId: string) => {
    if (request.current !== null) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(agentId);
    setProblem(null);
    try {
      await api.retryAgent(runId, agentId, controller.signal);
    } catch (failure) {
      if (controller.signal.aborted) return;
      const kind = failure instanceof ApiFailure ? failure.kind : "error";
      // Only a refusal because of another run names a run.
      const otherRun = failure instanceof ApiFailure && failure.details[0]?.run_id !== undefined;
      setProblem(
        kind === "conflict" && otherRun ? "Another run is in progress. Try again when it has finished."
        : kind === "conflict" ? "This agent cannot be retried now. The latest state is shown below."
        : kind === "unreachable" ? "The backend did not answer. Check the state below before you try again."
        : "The agent could not be started. The latest state is shown below.",
      );
    }
    request.current = null;
    setBusy(null);
    reload();
  };
  const control: RetryControl = { enabled, busy, retry };
  return { control, problem };
}

export function RunPage({ api, runId, section, canExecute }: {
  api: Api;
  runId: string;
  section: Section;
  canExecute: boolean;
}) {
  const [version, setVersion] = useState(0); // raise it to load everything again
  const reload = () => setVersion((n) => n + 1);
  const { control, problem } = useRetry(api, runId, canExecute, reload);
  const resource = useResource(
    useCallback((signal: AbortSignal) => api.getRun(runId, signal), [api, runId, version]),
    shouldPoll,
  );
  const detail = resource.data;

  return (
    <>
      <p className="crumb">
        {detail
          ? <a href={sectionHref(section, undefined, detail.run.tribunal_version)}>
              All Version {detail.run.tribunal_version} runs
            </a>
          : <a href="#/">Home</a>}
      </p>
      <h1>{HEADINGS[section]}</h1>
      <LoadState resource={resource} what="this run" />
      {detail && (
        <>
          <div className="run-bar">
            <strong className="version-tag">
              Version {detail.run.tribunal_version}: {VERSIONS[detail.run.tribunal_version].short}
            </strong>
            <Status value={detail.run.run_status} />
            <span>Started {formatTime(detail.run.created_at)}</span>
            <code>{detail.run.run_id}</code>
            <button type="button" onClick={reload}>
              Refresh results
            </button>
          </div>
          <div role="alert">{problem && <Notice tone="bad">{problem}</Notice>}</div>
          <RunNotice detail={detail} />
          {section === "tribunal" && <Proceedings detail={detail} control={control} />}
          {section === "arguments" && <ArgumentsView detail={detail} control={control} />}
          {section === "judgments" && <JudgmentsView detail={detail} control={control} />}
          {section === "audit" && <AuditView api={api} detail={detail} version={version} />}
        </>
      )}
    </>
  );
}

const EXPLANATIONS: Partial<Record<RunStatus, string>> = {
  FAILED: "This run could not be set up, so no agent ran. It needs a new run.",
  INTERRUPTED: "The backend restarted during this run. Everything that had finished is kept.",
};

function RunNotice({ detail }: { detail: RunDetail }) {
  const { run, agents } = detail;
  if (isRunning(run.run_status)) return <Progress agents={agents} />;
  if (run.run_status === "COMPLETED") {
    return (
      <Notice tone="good">
        <strong>All seven agents have finished.</strong> Read the arguments and the three
        separate judgments, then decide for yourself.
      </Notice>
    );
  }
  const missing = agents.filter((agent) => agent.current_status !== "COMPLETED");
  const judgesNeverStarted =
    run.run_status === "INCOMPLETE" &&
    agents.every((a) => (isJudge(a) ? a.attempt_count === 0 : a.current_status === "COMPLETED"));
  const explanation =
    EXPLANATIONS[run.run_status] ??
    (judgesNeverStarted
      ? "All four arguments are complete, but the judges could not be started."
      : "This run stopped before every agent succeeded. It is not a complete Tribunal.");
  return (
    <Notice tone={run.run_status === "FAILED" ? "bad" : "warn"}>
      <strong>{explanation}</strong>
      {(run.run_status === "INCOMPLETE" || run.run_status === "INTERRUPTED") && (
        <> Without a result: {missing.map((agent) => agent.name).join(", ")}.</>
      )}
    </Notice>
  );
}

/** How far a running run is. It counts finished agents, never verdicts. */
function Progress({ agents }: { agents: Agent[] }) {
  const finished = agents.filter((agent) => agent.current_status === "COMPLETED").length;
  const working = agents.filter((agent) => agent.current_status === "RUNNING");
  return (
    <Notice>
      <p role="status">
        <strong>
          {working.length > 0
            ? `Working now: ${working.map((agent) => agent.name).join(", ")}.`
            : "Preparing the next agent."}
        </strong>{" "}
        {finished} of {agents.length} agents have finished. This page updates itself.
      </p>
      <progress value={finished} max={agents.length} aria-label="Agents finished" />
    </Notice>
  );
}

function Proceedings({ detail, control }: { detail: RunDetail; control: RetryControl }) {
  const { run, agents } = detail;
  const advocates = agents.filter((agent) => !isJudge(agent));
  const judges = agents.filter(isJudge);
  const validated = advocates.filter((agent) => resultOf(agent) !== null).length;
  return (
    <>
      <Stage
        title="Advocates"
        summary={`${validated} of ${advocates.length} arguments passed validation. The judges start only when all four have.`}
        agents={advocates}
        control={control}
        runId={run.run_id}
        section="arguments"
      />
      <Stage
        title="Judges"
        summary="Each judge works alone and never sees another judge's answer."
        agents={judges}
        control={control}
        runId={run.run_id}
        section="judgments"
      />
      <ChargeSheetPanel sheet={run.charge_sheet} />
    </>
  );
}

function Stage({ title, summary, agents, control, runId, section }: {
  title: string;
  summary: string;
  agents: Agent[];
  control: RetryControl;
  runId: string;
  section: "arguments" | "judgments";
}) {
  return (
    <section className="panel" aria-label={title}>
      <h2>{title}</h2>
      <p className="quiet">{summary}</p>
      <ul className="agents">
        {agents.map((agent) => (
          <li key={agent.agent_id}>
            <div>
              <h3>{agent.name}</h3>
              <p className="quiet">{sideLabel(agent)}</p>
              <ModelLine agent={agent} />
            </div>
            <Status value={agent.current_status} />
            <Facts
              items={[
                ["Attempts", `${agent.attempt_count} of 2`],
                ["Finished", formatTime(agent.attempts.at(-1)?.completed_at ?? null)],
              ]}
            />
            <NoResult agent={agent} auditHref={sectionHref("audit", runId)} control={control} />
          </li>
        ))}
      </ul>
      <a href={sectionHref(section, runId)}>
        {section === "arguments" ? "Read the arguments" : "Read the judgments"}
      </a>
    </section>
  );
}
