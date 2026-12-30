import { CircleHelp, Clock, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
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
    <dl className="flex flex-col gap-1.5 text-sm">
      {status !== undefined && (
        <Detail term="Status">
          <Badge variant="outline">{status}</Badge>
        </Detail>
      )}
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
          <WaitingMark waiting={waiting} />
        </Detail>
      )}
    </dl>
  );
}

function Detail({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] sm:grid-cols-[8rem_minmax(0,1fr)] sm:gap-x-3">
      <dt className="text-muted-foreground">{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

// A wait on a question needs the owner; the others end by themselves.
const ASKS_OWNER = { icon: CircleHelp, look: "border-warning bg-warning-muted font-medium" };
const ENDS_BY_ITSELF = { icon: Clock, look: "border-input" };
const WAIT_LOOKS: Record<Waiting["kind"], { icon: LucideIcon; look: string }> = {
  decision: ASKS_OWNER,
  paused: ASKS_OWNER,
  design: ENDS_BY_ITSELF,
  step: ENDS_BY_ITSELF,
};

function WaitingMark({ waiting }: { waiting: Waiting }) {
  const { icon: Icon, look } = WAIT_LOOKS[waiting.kind];
  return (
    <span className={`inline-flex items-start gap-1.5 rounded-md border px-2 py-0.5 ${look}`}>
      <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0">
        <WaitingReason waiting={waiting} />
      </span>
    </span>
  );
}

function WaitingReason({ waiting }: { waiting: Waiting }) {
  switch (waiting.kind) {
    case "decision":
      return <>Your decision: {waiting.subject}</>;
    case "design":
      return <>For the design {waiting.design} to be approved</>;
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
