import { STEP_LABELS } from "../factory/labels";
import type { PlanWait, RunRecords, Usage } from "../factory/usage";
import { LocalTime } from "../ui/LocalTime";
import { count, duration, tokens } from "./format";
import { OUTCOME_LABELS } from "./labels";
import { RunTable } from "./RunTable";

interface Props {
  claude: Usage["claude"];
  readAt: number;
}

export function ClaudeSection({ claude, readAt }: Props) {
  return (
    <section className="card usage-section" aria-labelledby="usage-claude">
      <h2 id="usage-claude">Claude</h2>
      <Waits waits={claude.waits} readAt={readAt} />
      {claude.records === null ? (
        <p className="notice notice-error">The record of agent runs cannot be read.</p>
      ) : (
        <Records records={claude.records} />
      )}
    </section>
  );
}

function Waits({ waits, readAt }: { waits: PlanWait[]; readAt: number }) {
  if (waits.length === 0) return <p>The pipeline is not waiting on the plan limit.</p>;
  return (
    <div className="notice">
      <p>The pipeline is waiting on the plan limit.</p>
      <ul>
        {waits.map((wait, index) => (
          <li key={index}>
            {STEP_LABELS[wait.step]}:{" "}
            {Date.parse(wait.waits_until) > readAt ? (
              <>
                waits until <LocalTime value={wait.waits_until} />
              </>
            ) : (
              <>
                the wait is over (it ended <LocalTime value={wait.waits_until} />). The step
                continues when the pipeline next runs.
              </>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Records({ records }: { records: RunRecords }) {
  const { runs, totals, skipped_lines: skipped } = records;
  return (
    <>
      {skipped > 0 && (
        <p className="notice">
          Lines of the run record that cannot be used: {count(skipped)}. The totals leave them out.
        </p>
      )}
      {totals.runs === 0 ? (
        <p>No agent runs this month.</p>
      ) : (
        <>
          <Totals totals={totals} />
          {runs.length < totals.runs && (
            <p>
              Showing the newest {count(runs.length)} of {count(totals.runs)} runs.
            </p>
          )}
          <RunTable runs={runs} />
        </>
      )}
    </>
  );
}

function Totals({ totals }: { totals: RunRecords["totals"] }) {
  const figures: [string, string][] = [
    ["Runs", count(totals.runs)],
    ...Object.entries(OUTCOME_LABELS).flatMap(([outcome, label]): [string, string][] => {
      const runs = totals.outcomes[outcome as keyof typeof OUTCOME_LABELS];
      return runs ? [[label, count(runs)]] : [];
    }),
    ["Time", duration(totals.duration_seconds)],
    ["Input tokens", tokens(totals.input_tokens)],
    ["Output tokens", tokens(totals.output_tokens)],
  ];
  return (
    <>
      <dl className="usage-figures">
        {figures.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {totals.runs_without_tokens > 0 && (
        <p className="muted">
          Runs without token figures, not included in the token totals:{" "}
          {count(totals.runs_without_tokens)}.
        </p>
      )}
    </>
  );
}
