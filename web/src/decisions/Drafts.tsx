import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { Draft } from "../factory/model";
import type { WriteFailure } from "../factory/ports";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { failureMessage } from "../owner/failureMessage";
import { SECRET_NEEDED, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Notice } from "../ui/Notice";
import { Section } from "../ui/Section";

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
    <Section title="Drafts to confirm" headingRef={heading}>
      <div role="status">{report?.failed === false && <p>{report.text}</p>}</div>
      {report?.failed && (
        <Notice tone="error" role="alert">
          <p>{report.text}</p>
        </Notice>
      )}
      <Loaded reading={reading} about="drafts">
        {(drafts) =>
          drafts.length === 0 ? (
            <Hint>No drafts wait to be confirmed.</Hint>
          ) : (
            <ul className="divide-y">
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
    </Section>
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
      onFailed(SECRET_NEEDED);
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
    <li className="flex flex-wrap items-center justify-between gap-2 py-3">
      <p className="min-w-0">{nameOf(draft)}</p>
      <Button
        type="button"
        variant="outline"
        aria-label={`Confirm published: ${nameOf(draft)}`}
        aria-disabled={sending}
        onClick={() => void confirm()}
      >
        {sending ? "Confirming…" : "Confirm published"}
      </Button>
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
