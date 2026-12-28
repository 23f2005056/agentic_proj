import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiFailure, isRunning, type Api, type CaseRecord, type RunSummary } from "../api";
import { formatTime, Notice, sideLabel } from "../components";
import { sectionHref, type Version } from "../router";

function explain(failure: unknown): ReactNode {
  if (!(failure instanceof ApiFailure)) return "Something went wrong in this page.";
  if (failure.kind === "limit" && failure.details[0]?.reset_at !== undefined) {
    const { limit, reset_at } = failure.details[0];
    return `The daily limit of ${limit} runs has been reached. It resets at ${formatTime(String(reset_at))}. Retrying an agent in an existing run still works.`;
  }
  const other = failure.details[0]?.run_id;
  if (failure.kind === "conflict" && typeof other === "string") {
    return (
      <>
        Another run is already in progress, so nothing was started.{" "}
        <a href={sectionHref("tribunal", other)}>Follow it</a>
      </>
    );
  }
  if (failure.kind === "unreachable") {
    return "The backend did not answer, so the run may or may not have started. Press the button again: it cannot create a second run.";
  }
  return failure.message;
}

/** Starts a run after a separate confirmation. ``runs`` is null until it is known. */
export function StartPanel({ api, version, caseRecord, runs }: {
  api: Api;
  version: Version;
  caseRecord: CaseRecord;
  runs: RunSummary[] | null;
}) {
  // One key for each intended run, kept until the outcome is known. Null: not confirming.
  const [key, setKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ReactNode>(null);
  const request = useRef<AbortController | null>(null); // also blocks a double click
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (key !== null) heading.current?.focus();
  }, [key]);

  const models = caseRecord.versions.find((item) => item.version === version)?.models;
  const active = runs?.find((run) => isRunning(run.run_status));

  const start = async () => {
    if (key === null || request.current !== null) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setProblem(null);
    try {
      const run = await api.startRun(version, caseRecord.charge_sheet_template, key, controller.signal);
      window.location.hash = sectionHref("tribunal", run.run_id);
    } catch (failure) {
      if (controller.signal.aborted) return;
      // A run that was created but could not be dispatched is reported with its id.
      const created =
        failure instanceof ApiFailure && failure.kind === "error"
          ? failure.details[0]?.run_id : undefined;
      if (typeof created === "string") {
        window.location.hash = sectionHref("tribunal", created);
        return;
      }
      setProblem(explain(failure));
      request.current = null;
      setBusy(false);
    }
  };

  if (key === null) {
    return (
      <section className="panel" aria-labelledby="start">
        <h2 id="start">Start a Version {version} run</h2>
        {active ? (
          <p>
            A run is already in progress.{" "}
            <a href={sectionHref("tribunal", active.run_id)}>Follow it</a>
          </p>
        ) : (
          <p>Seven AI agents work on this charge sheet, one at a time. You confirm first.</p>
        )}
        <button
          type="button"
          disabled={runs === null || active !== undefined}
          onClick={() => setKey(crypto.randomUUID())}
        >
          Start Tribunal
        </button>
      </section>
    );
  }
  return (
    <section className="panel" aria-labelledby="confirm">
      <h2 id="confirm" ref={heading} tabIndex={-1}>Run all seven agents?</h2>
      <p>They run in this order, one at a time:</p>
      <ol className="order">
        {caseRecord.agents.map((agent) => (
          <li key={agent.agent_id}>
            {agent.name}, {sideLabel(agent)}: <code>{models?.[agent.agent_id]}</code>
          </li>
        ))}
      </ol>
      <p>
        Each agent makes one paid request to the model provider. The judges start only if all
        four arguments pass validation. The run counts towards the daily limit, which
        both versions share, and cannot be
        cancelled here.
      </p>
      <div className="actions">
        <button type="button" disabled={busy || active !== undefined} onClick={start}>
          {busy ? "Starting…" : "Start all seven agents"}
        </button>
        <button
          type="button"
          className="plain"
          disabled={busy}
          onClick={() => {
            setKey(null);
            setProblem(null);
          }}
        >
          Cancel
        </button>
      </div>
      <div role="alert">{problem && <Notice tone="bad">{problem}</Notice>}</div>
    </section>
  );
}
