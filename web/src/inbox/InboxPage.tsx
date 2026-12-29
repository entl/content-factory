import type { InboxIdea } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Loaded } from "../ui/Loaded";
import { LocalTime } from "../ui/LocalTime";
import { Page } from "../ui/Page";
import { ProgressDetails } from "../ui/ProgressDetails";
import { IdeaForm } from "./IdeaForm";

export function InboxPage({ title }: { title: string }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.inbox());
  return (
    <Page title={title}>
      <IdeaForm onAdded={reading.readNow} />
      <h2>Waiting ideas</h2>
      <Loaded reading={reading}>{(ideas) => <Ideas ideas={ideas} />}</Loaded>
    </Page>
  );
}

function Ideas({ ideas }: { ideas: InboxIdea[] }) {
  if (ideas.length === 0) return <p>The inbox is empty. Add an idea above.</p>;
  return (
    <ul className="cards">
      {ideas.map((idea) => (
        <li key={idea.slug} className="card">
          {idea.text === null ? (
            <>
              <h3>{idea.slug}</h3>
              <p>The text of this idea is missing.</p>
            </>
          ) : (
            <p className="idea-text">{idea.text}</p>
          )}
          <p className="muted">
            Added <LocalTime value={idea.created_at} />
          </p>
          <ProgressDetails progress={idea} />
        </li>
      ))}
    </ul>
  );
}
