import { useState } from "react";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { useSecretEntry, type SecretEntry } from "../owner/useSecretEntry";
import { Loaded } from "../ui/Loaded";
import { Page } from "../ui/Page";
import { DecisionCard } from "./DecisionCard";
import { DecisionLog } from "./DecisionLog";
import { Drafts } from "./Drafts";

export function DecisionsPage({ title }: { title: string }) {
  const secret = useSecretEntry();
  return (
    <Page title={title}>
      {/* One field for every answer and confirmation of the page. */}
      <form onSubmit={(event) => event.preventDefault()}>
        <SecretField entry={secret} />
        <div className="actions">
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
    <section aria-labelledby="decisions">
      <h2 id="decisions">Waiting for you</h2>
      <Loaded reading={reading} about="decisions">
        {(decisions) =>
          decisions.length === 0 ? (
            <p>Nothing is open.</p>
          ) : (
            <ul className="cards">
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
    </section>
  );
}
