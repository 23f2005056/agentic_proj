import type { CaseRecord } from "../api";
import { ChargeSheetPanel, LoadState, sideLabel } from "../components";
import type { Resource } from "../useResource";

export function Home({ caseRecord }: { caseRecord: Resource<CaseRecord> }) {
  const record = caseRecord.data;
  return (
    <>
      <div className="hero">
        <p className="case-line">Case {record?.case_id ?? "TRB-JS-001"}</p>
        <h1>{record?.title ?? "The Judgment of Jon Snow"}</h1>
        {record && <p className="question">{record.question}</p>}
        <p>
          Four AI advocates argue the case, two on each side. Three AI judges then give
          separate verdicts, without seeing each other's. Nothing combines them: the final
          judgment is yours.
        </p>
        <a className="button" href="#/tribunal">Enter the Tribunal</a>
      </div>
      <LoadState resource={caseRecord} what="the case" />
      {record && (
        <>
          <ChargeSheetPanel sheet={record} verdicts={record.allowed_verdicts} />
          <section className="panel">
            <h2>What to weigh</h2>
            <ul className="inline-list">
              {record.central_questions.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </section>
          <section className="panel">
            <h2>Who takes part</h2>
            <ul className="roster">
              {record.agents.map((agent) => (
                <li key={agent.agent_id}>
                  <strong>{agent.name}</strong> <span>{sideLabel(agent)}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}

export function About() {
  return (
    <>
      <h1>About the Tribunal</h1>
      <section className="panel prose">
        <h2>How it works</h2>
        <p>
          Two advocates defend Jon Snow's decision and two argue against it. Each works alone.
          When all four arguments pass validation, each judge receives the same charge sheet and
          the same four arguments, and never sees another judge's answer.
        </p>
        <h2>The judges</h2>
        <p>
          The judges apply frameworks inspired by Kant, Mill and Arendt. They are AI agents.
          They are not those philosophers and do not know how they would have decided.
        </p>
        <h2>What it cannot tell you</h2>
        <p>
          Validation checks the structure of an answer, not whether it is true. Agents can state
          wrong facts about the series, get the order of events wrong or argue badly. Check a
          claim before you rely on it.
        </p>
        <p>
          The question is moral and political, not one of criminal law. The verdicts are never
          counted, averaged or combined, and none of them is the answer. You decide.
        </p>
        <h2>This version</h2>
        <p>
          You can read recorded runs and their audit trails. A run can be started, and a failed
          agent retried, only on a computer where local execution has been switched on.
        </p>
      </section>
    </>
  );
}
