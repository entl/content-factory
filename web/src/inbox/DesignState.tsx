import { Link } from "react-router";
import { DESIGN_STEP_LABELS } from "../factory/labels";
import type { DesignJob } from "../factory/model";
import { LocalTime } from "../ui/LocalTime";

/** Where a design job stands. */
export function DesignState({ job }: { job: DesignJob }) {
  if (job.status === "approved") return <p>Design approved: {job.name}</p>;
  if (job.status === "rejected") return <p>Design rejected: {job.name}</p>;
  return (
    <p>
      Design {job.name}: {DESIGN_STEP_LABELS[job.step]}, round {job.round}. <Waiting job={job} />
    </p>
  );
}

function Waiting({ job }: { job: DesignJob }) {
  switch (job.waiting_for) {
    case "production":
      return <>Waits for production.</>;
    case "plan":
      return (
        <>
          Waits for the plan limit
          {job.waits_until !== null && (
            <>
              {" "}
              until <LocalTime value={job.waits_until} />
            </>
          )}
          .
        </>
      );
    case "owner":
      return (
        <>
          Waits for you: <Link to={`/decisions#decision-${job.decision_id}`}>open the decision</Link>.
        </>
      );
    case null:
      return <>Running now.</>;
  }
}
