import type { AdvocateOutput, Agent, RunDetail } from "../api";
import { ModelLine, NoResult, resultOf, sideLabel, Status, type RetryControl } from "../components";
import { sectionHref } from "../router";

export function ArgumentsView({ detail, control }: { detail: RunDetail; control: RetryControl }) {
  return (
    <>
      <p className="lead">
        These are arguments, not established facts. Validation checks their structure only.
      </p>
      <div className="benches">
        {(["defence", "prosecution"] as const).map((side) => (
          <section key={side} aria-label={sideLabel({ side })}>
            <h2>{sideLabel({ side })}</h2>
            {detail.agents
              .filter((agent) => agent.side === side)
              .map((agent) => (
                <Argument key={agent.agent_id} agent={agent} runId={detail.run.run_id} control={control} />
              ))}
          </section>
        ))}
      </div>
    </>
  );
}

function Argument({ agent, runId, control }: {
  agent: Agent;
  runId: string;
  control: RetryControl;
}) {
  const output = resultOf<AdvocateOutput>(agent);
  return (
    <article className="panel" aria-label={agent.name}>
      <header className="card-head">
        <div>
          <h3>{agent.name}</h3>
          <ModelLine agent={agent} />
        </div>
        <Status value={agent.current_status} />
      </header>
      <NoResult agent={agent} auditHref={sectionHref("audit", runId)} control={control} />
      {output && (
        <div className="prose">
          <h4>Position</h4>
          <p className="stance">{output.position}</p>
          <h4>Supporting points</h4>
          <ol>
            {output.supporting_arguments.map((point, index) => <li key={index}>{point}</li>)}
          </ol>
          <h4>Strongest point against</h4>
          <p>{output.strongest_point_against}</p>
          <h4>Response</h4>
          <p>{output.response_to_opposing_point}</p>
          <h4>Doubt</h4>
          <p>{output.doubt}</p>
          <h4>Closing statement</h4>
          <p>{output.closing}</p>
        </div>
      )}
    </article>
  );
}
