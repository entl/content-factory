import { useRef, useState, type FormEvent } from "react";
import type { AddResult } from "../factory/ports";
import { useServices } from "../live/services";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { useSecretEntry } from "../owner/useSecretEntry";
import { resultMessage } from "./resultMessage";

export function IdeaForm({ onAdded }: { onAdded: () => void }) {
  const { api } = useServices();
  const secretEntry = useSecretEntry();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<AddResult | null>(null);
  // State changes too late to stop a second submit in the same moment.
  const inFlight = useRef(false);
  const textField = useRef<HTMLTextAreaElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current) return;
    const secret = secretEntry.take(textField.current);
    // The field is required, but only of something other than blanks.
    if (secret === null) return;
    inFlight.current = true;
    setSending(true);
    setResult(null);
    const outcome = await api.addIdea(text, secret);
    inFlight.current = false;
    setSending(false);
    setResult(outcome);
    if (outcome.kind === "added" || outcome.kind === "known") {
      setText("");
      onAdded();
    }
    secretEntry.judge(outcome);
  }

  return (
    <form onSubmit={(event) => void submit(event)}>
      <label htmlFor="idea">New idea</label>
      <textarea
        id="idea"
        ref={textField}
        rows={4}
        required
        readOnly={sending}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <SecretField entry={secretEntry} />
      <div className="actions">
        {/* Not `disabled`, which would drop the focus. */}
        <button type="submit" aria-disabled={sending}>
          {sending ? "Adding…" : "Add idea"}
        </button>
        <ReplaceSecretButton entry={secretEntry} />
      </div>
      <p role="status">{result && resultMessage(result)}</p>
    </form>
  );
}
