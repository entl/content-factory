import { Badge } from "@/components/ui/badge";
import type { InboxIdea } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { useSecretEntry, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { LocalTime } from "../ui/LocalTime";
import { Page } from "../ui/Page";
import { ProgressDetails } from "../ui/ProgressDetails";
import { Section } from "../ui/Section";
import { DesignJobs } from "./DesignJobs";
import { IdeaDesign } from "./IdeaDesign";
import { IdeaForm } from "./IdeaForm";

export function InboxPage({ title }: { title: string }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.inbox());
  // One field for every write of the page.
  const secret = useSecretEntry();
  return (
    <Page title={title}>
      <IdeaForm secret={secret} onAdded={reading.readNow} />
      <DesignJobs />
      <Section title="Waiting ideas">
        <Loaded reading={reading}>
          {(ideas) => <Ideas ideas={ideas} secret={secret} onStarted={reading.readNow} />}
        </Loaded>
      </Section>
    </Page>
  );
}

interface IdeasProps {
  ideas: InboxIdea[];
  secret: SecretEntry;
  onStarted: () => void;
}

function Ideas({ ideas, secret, onStarted }: IdeasProps) {
  if (ideas.length === 0) return <Hint>The inbox is empty. Add an idea above.</Hint>;
  return (
    <ul className="divide-y">
      {ideas.map((idea) => (
        <li key={idea.slug} className="flex flex-col gap-2 py-3 first:pt-0">
          {idea.origin === "researcher" && <Badge variant="outline">From the researcher</Badge>}
          {idea.text === null ? (
            <>
              <h3>{idea.slug}</h3>
              <p>The text of this idea is missing.</p>
            </>
          ) : (
            <p className="wrap-break-word whitespace-pre-wrap">{idea.text}</p>
          )}
          <Hint>
            Added <LocalTime value={idea.created_at} />
          </Hint>
          <ProgressDetails progress={idea} />
          <IdeaDesign idea={idea} secret={secret} onStarted={onStarted} />
        </li>
      ))}
    </ul>
  );
}
