import type { ReactNode } from "react";
import { stepRunLabel } from "../factory/labels";
import type { Progress, Waiting } from "../factory/model";
import { LocalTime } from "./LocalTime";

interface Props {
  progress: Progress;
  status?: string;
}

/** Where a serial, an episode or an idea stands. */
export function ProgressDetails({ progress, status }: Props) {
  const { current_step, activity, waiting } = progress;
  return (
    <dl>
      {status !== undefined && <Detail term="Status">{status}</Detail>}
      <Detail term="Current step">
        {current_step === null ? "Nothing has run yet" : stepRunLabel(current_step)}
      </Detail>
      <Detail term="Running now">
        {activity.length === 0 ? (
          "Nothing"
        ) : (
          <ul>
            {activity.map((run) => (
              <li key={run.id}>{stepRunLabel(run)}</li>
            ))}
          </ul>
        )}
      </Detail>
      {waiting !== null && (
        <Detail term="Waiting">
          <WaitingReason waiting={waiting} />
        </Detail>
      )}
    </dl>
  );
}

function Detail({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div>
      <dt>{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function WaitingReason({ waiting }: { waiting: Waiting }) {
  switch (waiting.kind) {
    case "decision":
      return <>Your decision: {waiting.subject}</>;
    case "paused":
      return <>Paused: a question about an earlier episode is open</>;
    case "step": {
      const { waiting_reason: reason, waits_until: until } = waiting;
      if (reason === null && until === null) return <>For a step to go on</>;
      return (
        <>
          {reason}
          {reason !== null && until !== null && ", "}
          {until !== null && (
            <>
              until <LocalTime value={until} />
            </>
          )}
        </>
      );
    }
  }
}
