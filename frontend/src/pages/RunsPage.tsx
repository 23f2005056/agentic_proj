import { useCallback, useState } from "react";
import { isRunning, type Api, type CaseRecord, type RunList } from "../api";
import { ChargeSheetPanel, formatTime, LoadState, Notice, Status } from "../components";
import { sectionHref, type Section } from "../router";
import { useResource, type Resource } from "../useResource";
import { StartPanel } from "./StartPanel";

const PAGE = 20;
const HEADINGS: Record<Section, string> = {
  tribunal: "The Tribunal",
  arguments: "Arguments: choose a run",
  judgments: "Judgments: choose a run",
  audit: "Audit trail: choose a run",
};

const shouldPoll = (list: RunList) => list.runs.some((run) => isRunning(run.run_status));

export function RunsPage({ api, section, caseRecord, canExecute }: {
  api: Api;
  section: Section;
  caseRecord: Resource<CaseRecord>;
  canExecute: boolean;
}) {
  const [offset, setOffset] = useState(0);
  const runs = useResource(
    useCallback((signal: AbortSignal) => api.listRuns(PAGE, offset, signal), [api, offset]),
    shouldPoll,
  );
  const list = runs.data;

  return (
    <>
      <h1>{HEADINGS[section]}</h1>
      {section === "tribunal" && (
        <>
          <LoadState resource={caseRecord} what="the case" />
          {caseRecord.data && (
            <ChargeSheetPanel
              sheet={caseRecord.data}
              verdicts={caseRecord.data.allowed_verdicts}
            />
          )}
          {!canExecute && (
            <Notice>
              <strong>Starting a new run is switched off in this version.</strong> You can open
              any recorded run below.
            </Notice>
          )}
          {/* The newest runs are on the first page, so a run in progress is seen there. */}
          {canExecute && caseRecord.data && offset === 0 && (
            <StartPanel api={api} caseRecord={caseRecord.data} runs={list?.runs ?? null} />
          )}
        </>
      )}
      <section className="panel" aria-labelledby="runs">
        <h2 id="runs">Recorded runs</h2>
        <LoadState resource={runs} what="the runs" />
        {list?.total === 0 && <p>No runs have been recorded yet.</p>}
        {list && list.runs.length > 0 && (
          <ul className="runs">
            {list.runs.map((run) => (
              <li key={run.run_id}>
                <a href={sectionHref(section, run.run_id)}>{formatTime(run.created_at)}</a>
                <Status value={run.run_status} />
                <span>
                  {run.agent_summary.completed} of {run.agent_summary.total} agents completed
                </span>
                <code>{run.run_id}</code>
              </li>
            ))}
          </ul>
        )}
        {list && (list.offset > 0 || list.offset + list.runs.length < list.total) && (
          <p className="pager">
            <button
              type="button"
              disabled={list.offset === 0}
              onClick={() => setOffset(Math.max(0, list.offset - PAGE))}
            >
              Newer runs
            </button>
            <button
              type="button"
              disabled={list.offset + list.runs.length >= list.total}
              onClick={() => setOffset(list.offset + PAGE)}
            >
              Older runs
            </button>
          </p>
        )}
      </section>
    </>
  );
}
