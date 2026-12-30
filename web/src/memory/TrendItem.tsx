import { Link } from "react-router";
import { TREND_STAGE_LABELS } from "../factory/labels";
import type { Trend, TrendIdea } from "../factory/model";
import { ExternalLink } from "../ui/ExternalLink";
import { Hint } from "../ui/Hint";
import { useLinkedItem } from "../ui/useLinkedItem";

export function TrendItem({ trend }: { trend: Trend }) {
  const linked = useLinkedItem<HTMLLIElement>(`trend-${trend.id}`);
  return (
    <li {...linked} className="flex flex-col gap-2 py-3 text-sm first:pt-0">
      <h3>{trend.name}</h3>
      <Hint>
        Stage: {TREND_STAGE_LABELS[trend.stage]}. Last seen{" "}
        <time dateTime={trend.last_seen}>{trend.last_seen}</time>
      </Hint>
      <ul aria-label={`Evidence: ${trend.name}`} className="flex flex-col gap-1">
        {trend.evidence.map(({ seen, address, text }, index) => (
          // Evidence has no identity, and the list holds no state.
          <li key={index}>
            <time dateTime={seen}>{seen}</time> <ExternalLink address={address} /> {text}
          </li>
        ))}
      </ul>
      {trend.ideas.length === 0 ? (
        <Hint>No ideas were made from it.</Hint>
      ) : (
        <ul aria-label={`Ideas: ${trend.name}`} className="flex flex-col gap-1">
          {trend.ideas.map((idea) => (
            <li key={idea.slug}>
              <Idea idea={idea} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function Idea({ idea }: { idea: TrendIdea }) {
  switch (idea.status) {
    case "inbox":
      return (
        <>
          Idea <Link to={`/inbox#idea-${idea.slug}`}>{idea.slug}</Link>: in the inbox.
        </>
      );
    case "started":
      return (
        <>
          Idea {idea.slug}: started as serial {idea.serial_slug}. <Link to="/">See the board</Link>.
        </>
      );
    case "dropped":
      return <>Idea {idea.slug}: dropped.</>;
  }
}
