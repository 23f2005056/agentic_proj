import { useCallback, useState } from "react";
import { isJudge, isRunning, type Agent, type Api, type RunDetail, type RunStatus } from "../api";
import {
  ChargeSheetPanel, Facts, formatTime, LoadState, NoResult, Notice, resultOf, sideLabel, Status,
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

export function RunPage({ api, runId, section }: { api: Api; runId: string; section: Section }) {
  const [version, setVersion] = useState(0); // raised by "Refresh results"
  const resource = useResource(
    useCallback((signal: AbortSignal) => api.getRun(runId, signal), [api, runId, version]),
    shouldPoll,
  );
  const detail = resource.data;

  return (
    <>
      <p className="crumb"><a href={sectionHref(section)}>All runs</a></p>
      <h1>{HEADINGS[section]}</h1>
      <LoadState resource={resource} what="this run" />
      {detail && (
        <>
          <div className="run-bar">
            <Status value={detail.run.run_status} />
            <span>Started {formatTime(detail.run.created_at)}</span>
            <code>{detail.run.run_id}</code>
            <button type="button" onClick={() => setVersion((n) => n + 1)}>
              Refresh results
            </button>
          </div>
          <RunNotice detail={detail} />
          {section === "tribunal" && <Proceedings detail={detail} />}
          {section === "arguments" && <ArgumentsView detail={detail} />}
          {section === "judgments" && <JudgmentsView detail={detail} />}
          {section === "audit" && <AuditView api={api} detail={detail} version={version} />}
        </>
      )}
    </>
  );
}

const EXPLANATIONS: Partial<Record<RunStatus, string>> = {
  CREATED: "This run has been created and its agents have not started. This page updates itself.",
  ADVOCATES_RUNNING: "The advocates are working. This page updates itself.",
  JUDGES_RUNNING: "The judges are working. This page updates itself.",
  FAILED: "This run could not be set up, so no agent ran. It needs a new run.",
  INTERRUPTED: "The backend restarted during this run. Everything that had finished is kept.",
};

function RunNotice({ detail }: { detail: RunDetail }) {
  const { run, agents } = detail;
  if (run.run_status === "COMPLETED") return null;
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
    <Notice tone={run.run_status === "FAILED" ? "bad" : isRunning(run.run_status) ? "info" : "warn"}>
      <strong>{explanation}</strong>
      {(run.run_status === "INCOMPLETE" || run.run_status === "INTERRUPTED") && (
        <> Without a result: {missing.map((agent) => agent.name).join(", ")}.</>
      )}
    </Notice>
  );
}

function Proceedings({ detail }: { detail: RunDetail }) {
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
        runId={run.run_id}
        section="arguments"
      />
      <Stage
        title="Judges"
        summary="Each judge works alone and never sees another judge's answer."
        agents={judges}
        runId={run.run_id}
        section="judgments"
      />
      <ChargeSheetPanel sheet={run.charge_sheet} />
    </>
  );
}

function Stage({ title, summary, agents, runId, section }: {
  title: string;
  summary: string;
  agents: Agent[];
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
            </div>
            <Status value={agent.current_status} />
            <Facts
              items={[
                ["Attempts", `${agent.attempt_count} of 2`],
                ["Finished", formatTime(agent.attempts.at(-1)?.completed_at ?? null)],
              ]}
            />
            <NoResult agent={agent} auditHref={sectionHref("audit", runId)} />
          </li>
        ))}
      </ul>
      <a href={sectionHref(section, runId)}>
        {section === "arguments" ? "Read the arguments" : "Read the judgments"}
      </a>
    </section>
  );
}
