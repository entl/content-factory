import { Link } from "react-router";
import { WORKER_NOTICES } from "../factory/labels";
import type { Analysis, EndedAnalysis, UnfinishedAnalysis } from "../factory/model";
import { LocalTime } from "../ui/LocalTime";
import { Notice } from "../ui/Notice";

export function AnalysisState({ analysis }: { analysis: Analysis }) {
  const { unfinished, last, scheduled, next_due, worker } = analysis;
  const stopped = WORKER_NOTICES[worker];
  return (
    <div className="flex flex-col gap-2 text-sm">
      {stopped !== null && (
        <Notice tone="warning">
          <p>{stopped} An analysis starts once the factory runs.</p>
        </Notice>
      )}
      {unfinished !== null && <Unfinished analysis={unfinished} progressing={stopped === null} />}
      {last === null ? <p>No analysis has ended yet.</p> : <Last analysis={last} />}
      {!scheduled && <p>The schedule is off: an analysis runs only when you ask for one.</p>}
      {next_due !== null && unfinished === null && (
        <p>
          Next scheduled analysis is due: <LocalTime value={next_due} />
        </p>
      )}
    </div>
  );
}

interface UnfinishedProps {
  analysis: UnfinishedAnalysis;
  progressing: boolean;
}

function Unfinished({ analysis, progressing }: UnfinishedProps) {
  const { status, origin, requested_at, waits_until } = analysis;
  return (
    <p className="font-medium">
      Analysis asked for by {origin === "owner" ? "you" : "the schedule"} at{" "}
      <LocalTime value={requested_at} />.{" "}
      {!progressing ? (
        "It has not finished."
      ) : status === "running" ? (
        "Running."
      ) : waits_until !== null ? (
        <>
          Waiting for the plan limit until <LocalTime value={waits_until} />.
        </>
      ) : status === "waiting" ? (
        "Waiting for the plan limit."
      ) : (
        "Waiting to start."
      )}
    </p>
  );
}

function Last({ analysis }: { analysis: EndedAnalysis }) {
  const { status, ended_at, failure_reason, decision_id, decision_open } = analysis;
  if (status === "succeeded") {
    return (
      <p>
        Last analysis: done at <LocalTime value={ended_at} />.
      </p>
    );
  }
  return (
    <>
      <p>
        Last analysis: failed at <LocalTime value={ended_at} />.{" "}
        {failure_reason === null ? "The reason was not recorded." : `Reason: ${failure_reason}.`}
      </p>
      {decision_open && (
        <p>
          It waits for you:{" "}
          <Link to={`/decisions#decision-${decision_id}`}>open the decision</Link>.
        </p>
      )}
    </>
  );
}
