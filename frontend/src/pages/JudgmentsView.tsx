import { isJudge, type Agent, type JudgeOutput, type RunDetail } from "../api";
import { ModelLine, NoResult, resultOf, sideLabel, Status, type RetryControl } from "../components";
import { sectionHref } from "../router";

// The verdicts stay separate. Do not count, compare or summarise them here.
export function JudgmentsView({ detail, control }: { detail: RunDetail; control: RetryControl }) {
  return (
    <>
      <p className="lead">
        Each judge answered alone. The verdicts are not combined, and none of them is final:
        read the reasons and decide for yourself.
      </p>
      <div className="judges">
        {detail.agents.filter(isJudge).map((agent) => (
          <Judgment key={agent.agent_id} agent={agent} runId={detail.run.run_id} control={control} />
        ))}
      </div>
    </>
  );
}

function Judgment({ agent, runId, control }: {
  agent: Agent;
  runId: string;
  control: RetryControl;
}) {
  const output = resultOf<JudgeOutput>(agent);
  return (
    <article className="panel judge" aria-label={agent.name}>
      <header>
        <h2>{agent.name}</h2>
        <p className="quiet">{sideLabel(agent)}</p>
        <ModelLine agent={agent} />
        <Status value={agent.current_status} />
      </header>
      <NoResult agent={agent} auditHref={sectionHref("audit", runId)} control={control} />
      {output && (
        <>
          <div>
            <h3>Verdict</h3>
            <p className="verdict">{output.verdict}</p>
          </div>
          <div className="prose">
            <h3>Main principle</h3>
            <p>{output.main_principle}</p>
          </div>
          <div className="prose">
            <h3>Reasons</h3>
            <ol>{output.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ol>
          </div>
          <div className="prose">
            <h3>Strongest objection</h3>
            <p>{output.strongest_objection}</p>
          </div>
          <div className="prose">
            <h3>Response</h3>
            <p>{output.response_to_objection}</p>
          </div>
          <div className="prose">
            <h3>Doubt that could change the verdict</h3>
            <p>{output.doubt}</p>
          </div>
        </>
      )}
    </article>
  );
}
