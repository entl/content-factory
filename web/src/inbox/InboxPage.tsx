import { Link } from "react-router";
import { Badge } from "@/components/ui/badge";
import type { InboxIdea } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { useSecretEntry, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { LocalTime } from "../ui/LocalTime";
import { Notice } from "../ui/Notice";
import { Page } from "../ui/Page";
import { ProgressDetails } from "../ui/ProgressDetails";
import { Section } from "../ui/Section";
import { useLinkedItem } from "../ui/useLinkedItem";
import { DesignJobs } from "./DesignJobs";
import { IdeaDesign } from "./IdeaDesign";
import { IdeaForm } from "./IdeaForm";
import { IdeaTrends } from "./IdeaTrends";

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
        <Idea key={idea.slug} idea={idea} secret={secret} onStarted={onStarted} />
      ))}
    </ul>
  );
}

interface IdeaProps {
  idea: InboxIdea;
  secret: SecretEntry;
  onStarted: () => void;
}

function Idea({ idea, secret, onStarted }: IdeaProps) {
  const linked = useLinkedItem<HTMLLIElement>(`idea-${idea.slug}`);
  return (
    <li {...linked} className="flex flex-col gap-2 py-3 first:pt-0">
      {idea.origin === "researcher" && <Badge variant="outline">From the researcher</Badge>}
      {idea.text === null ? (
        <>
          <h3>{idea.slug}</h3>
          <p>The text of this idea is missing.</p>
        </>
      ) : (
        <p className="wrap-break-word whitespace-pre-wrap">{idea.text}</p>
      )}
      <IdeaTrends trends={idea.trends} />
      <Hint>
        Added <LocalTime value={idea.created_at} />
      </Hint>
      <ProgressDetails progress={idea} />
      {idea.design_needs_image !== null && (
        <Notice tone="warning">
          <p>
            Its design needs an image.{" "}
            <Link to={`/designs#design-${idea.design_needs_image}`}>Open the design</Link>
          </p>
        </Notice>
      )}
      <IdeaDesign idea={idea} secret={secret} onStarted={onStarted} />
    </li>
  );
}
