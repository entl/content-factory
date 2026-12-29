import { useState } from "react";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { useSecretEntry, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Page } from "../ui/Page";
import { Section } from "../ui/Section";
import { DecisionCard } from "./DecisionCard";
import { DecisionLog } from "./DecisionLog";
import { Drafts } from "./Drafts";

export function DecisionsPage({ title }: { title: string }) {
  const secret = useSecretEntry();
  return (
    <Page title={title}>
      {/* One field for every answer and confirmation of the page. */}
      <form onSubmit={(event) => event.preventDefault()} className="flex flex-col gap-3">
        <SecretField entry={secret} />
        <div className="flex flex-wrap gap-2">
          <ReplaceSecretButton entry={secret} />
        </div>
      </form>
      <Decisions secret={secret} />
      <Drafts secret={secret} />
    </Page>
  );
}

function Decisions({ secret }: { secret: SecretEntry }) {
  const { api } = useServices();
  const [log] = useState(() => new DecisionLog(api));
  const reading = useLiveReading(() => log.read());
  return (
    <Section title="Waiting for you">
      <Loaded reading={reading} about="decisions">
        {(decisions) =>
          decisions.length === 0 ? (
            <Hint>Nothing is open.</Hint>
          ) : (
            <ul className="flex flex-col gap-4">
              {decisions.map((decision) => (
                <DecisionCard
                  key={decision.id}
                  decision={decision}
                  secret={secret}
                  onAnswered={(answered) => log.record(answered)}
                />
              ))}
            </ul>
          )
        }
      </Loaded>
    </Section>
  );
}
