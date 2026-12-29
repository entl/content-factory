import { useRef, useState } from "react";
import type { Draft } from "../factory/model";
import type { WriteFailure } from "../factory/ports";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { failureMessage } from "../owner/failureMessage";
import type { SecretEntry } from "../owner/useSecretEntry";
import { Loaded } from "../ui/Loaded";

type Report = { failed: boolean; text: string };

/** The sent drafts that the owner has not yet confirmed as published. */
export function Drafts({ secret }: { secret: SecretEntry }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.unconfirmedDrafts());
  const [report, setReport] = useState<Report | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  function confirmed(draft: Draft) {
    setReport({ failed: false, text: `Confirmed as published: ${nameOf(draft)}.` });
    // The button that had the focus is about to go.
    heading.current?.focus();
    reading.readNow();
  }

  return (
    <section aria-labelledby="drafts">
      <h2 id="drafts" ref={heading} tabIndex={-1}>
        Drafts to confirm
      </h2>
      <div role="status">{report?.failed === false && <p>{report.text}</p>}</div>
      {report?.failed && (
        <p className="notice notice-error" role="alert">
          {report.text}
        </p>
      )}
      <Loaded reading={reading} about="drafts">
        {(drafts) =>
          drafts.length === 0 ? (
            <p>No drafts wait to be confirmed.</p>
          ) : (
            <ul className="cards">
              {drafts.map((draft) => (
                <DraftItem
                  key={draft.publication_id}
                  draft={draft}
                  secret={secret}
                  onSending={() => setReport(null)}
                  onConfirmed={() => confirmed(draft)}
                  onFailed={(text) => setReport({ failed: true, text })}
                />
              ))}
            </ul>
          )
        }
      </Loaded>
    </section>
  );
}

interface ItemProps {
  draft: Draft;
  secret: SecretEntry;
  onSending: () => void;
  onConfirmed: () => void;
  onFailed: (text: string) => void;
}

function DraftItem({ draft, secret, onSending, onConfirmed, onFailed }: ItemProps) {
  const { api } = useServices();
  const [sending, setSending] = useState(false);
  const inFlight = useRef(false);

  async function confirm() {
    if (inFlight.current) return;
    const taken = secret.take();
    if (taken === null) {
      onFailed("Enter the owner secret first.");
      secret.focus();
      return;
    }
    inFlight.current = true;
    setSending(true);
    onSending();
    const outcome = await api.confirmDraft(draft.publication_id, taken);
    inFlight.current = false;
    setSending(false);
    secret.judge(outcome);
    if (outcome.kind === "confirmed") onConfirmed();
    else onFailed(problemOf(draft, outcome));
  }

  return (
    <li className="card">
      <p>{nameOf(draft)}</p>
      <button
        type="button"
        aria-label={`Confirm published: ${nameOf(draft)}`}
        aria-disabled={sending}
        onClick={() => void confirm()}
      >
        {sending ? "Confirming…" : "Confirm published"}
      </button>
    </li>
  );
}

function nameOf({ serial_slug, episode_number, platform }: Draft): string {
  return `${serial_slug} episode ${episode_number} on ${platform}`;
}

function problemOf(draft: Draft, failure: WriteFailure): string {
  const reason = failure.kind === "failed" ? failure.detail : failureMessage(failure);
  return `Could not confirm ${nameOf(draft)}: ${reason}`;
}
