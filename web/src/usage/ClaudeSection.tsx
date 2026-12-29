import { STEP_LABELS } from "../factory/labels";
import type { PlanWait, RunRecords, Usage } from "../factory/usage";
import { Hint } from "../ui/Hint";
import { LocalTime } from "../ui/LocalTime";
import { Notice } from "../ui/Notice";
import { Section } from "../ui/Section";
import { Figures } from "./Figures";
import { count, duration, tokens } from "./format";
import { OUTCOME_LABELS } from "./labels";
import { RunTable } from "./RunTable";

interface Props {
  claude: Usage["claude"];
  readAt: number;
}

export function ClaudeSection({ claude, readAt }: Props) {
  return (
    <Section title="Claude">
      <Waits waits={claude.waits} readAt={readAt} />
      {claude.records === null ? (
        <Notice tone="error">
          <p>The record of agent runs cannot be read.</p>
        </Notice>
      ) : (
        <Records records={claude.records} />
      )}
    </Section>
  );
}

function Waits({ waits, readAt }: { waits: PlanWait[]; readAt: number }) {
  if (waits.length === 0) return <Hint>The pipeline is not waiting on the plan limit.</Hint>;
  return (
    <Notice tone="warning">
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
    </Notice>
  );
}

function Records({ records }: { records: RunRecords }) {
  const { runs, totals, skipped_lines: skipped } = records;
  return (
    <>
      {skipped > 0 && (
        <Notice tone="warning">
          <p>
            Lines of the run record that cannot be used: {count(skipped)}. The totals leave them out.
          </p>
        </Notice>
      )}
      {totals.runs === 0 ? (
        <Hint>No agent runs this month.</Hint>
      ) : (
        <>
          <Totals totals={totals} />
          {runs.length < totals.runs && (
            <Hint>
              Showing the newest {count(runs.length)} of {count(totals.runs)} runs.
            </Hint>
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
      <Figures figures={figures} />
      {totals.runs_without_tokens > 0 && (
        <Hint>
          Runs without token figures, not included in the token totals:{" "}
          {count(totals.runs_without_tokens)}.
        </Hint>
      )}
    </>
  );
}
