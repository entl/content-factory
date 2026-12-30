import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import type { Trend, UnreadableTrend } from "../factory/model";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Notice } from "../ui/Notice";
import { Section } from "../ui/Section";
import { TrendItem } from "./TrendItem";

export function TrendSections() {
  const { api } = useServices();
  const reading = useLiveReading(() => api.trends());
  return (
    <Loaded reading={reading} about="trends">
      {({ active, archived, unreadable }) => (
        <>
          {unreadable.length > 0 && <Unreadable files={unreadable} />}
          <Section title="Active trends">
            <Trends trends={active} empty="No active trends yet." />
          </Section>
          <Section title="Archived trends">
            <Trends trends={archived} empty="No archived trends." />
          </Section>
        </>
      )}
    </Loaded>
  );
}

function Trends({ trends, empty }: { trends: Trend[]; empty: string }) {
  if (trends.length === 0) return <Hint>{empty}</Hint>;
  return (
    <ul className="divide-y">
      {trends.map((trend) => (
        <TrendItem key={trend.id} trend={trend} />
      ))}
    </ul>
  );
}

function Unreadable({ files }: { files: UnreadableTrend[] }) {
  return (
    <Notice tone="warning">
      <p>Some trend files cannot be read:</p>
      <ul>
        {files.map(({ name, archived, reason }) => (
          <li key={`${archived} ${name}`}>
            {name}
            {archived && " (archive)"}: {reason}
          </li>
        ))}
      </ul>
    </Notice>
  );
}
