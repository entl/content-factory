import { Fragment } from "react";
import { Link } from "react-router";
import type { IdeaTrend } from "../factory/model";

/** The trends a researcher's idea was made from. */
export function IdeaTrends({ trends }: { trends: IdeaTrend[] }) {
  if (trends.length === 0) return null;
  return (
    <p className="text-sm">
      Trends:{" "}
      {trends.map((trend, index) => (
        <Fragment key={trend.id}>
          {index > 0 && ", "}
          <Trend trend={trend} />
        </Fragment>
      ))}
    </p>
  );
}

function Trend({ trend: { id, name, state } }: { trend: IdeaTrend }) {
  if (state === "not_found") return <>{name}</>;
  return (
    <>
      <Link to={`/memory#trend-${id}`}>{name}</Link>
      {state === "archived" && " (archived)"}
    </>
  );
}
