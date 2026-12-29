import type { AgentRun } from "../factory/usage";
import { LocalTime } from "../ui/LocalTime";
import { duration, tokens } from "./format";
import { OUTCOME_LABELS } from "./labels";

export function RunTable({ runs }: { runs: AgentRun[] }) {
  return (
    // Focusable, so that the keyboard can scroll it on a narrow screen.
    <div className="table-scroll" role="region" aria-label="Table of agent runs" tabIndex={0}>
      <table>
        <caption>Agent runs, newest first</caption>
        <thead>
          <tr>
            <th scope="col">Started</th>
            <th scope="col">Role</th>
            <th scope="col">Model</th>
            <th scope="col">Attempt</th>
            <th scope="col">Duration</th>
            <th scope="col">Outcome</th>
            <th scope="col">Input tokens</th>
            <th scope="col">Output tokens</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={`${run.started_at} ${run.role} ${run.attempt}`}>
              <td>
                <LocalTime value={run.started_at} />
              </td>
              <td>{run.role}</td>
              <td>{run.model}</td>
              <td className="figure">{run.attempt}</td>
              <td className="figure">{duration(run.duration_seconds)}</td>
              <td>{OUTCOME_LABELS[run.outcome]}</td>
              <td className="figure">{tokens(run.input_tokens)}</td>
              <td className="figure">{tokens(run.output_tokens)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
