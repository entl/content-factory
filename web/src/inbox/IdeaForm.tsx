import { useRef, useState, type FormEvent } from "react";
import type { AddResult } from "../factory/ports";
import { useServices } from "../live/services";
import { resultMessage } from "./resultMessage";
import { useOwnerSecret } from "./useOwnerSecret";

export function IdeaForm({ onAdded }: { onAdded: () => void }) {
  const { api } = useServices();
  const owner = useOwnerSecret();
  const [text, setText] = useState("");
  const [entered, setEntered] = useState("");
  const [replacing, setReplacing] = useState(false);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<AddResult | null>(null);
  // State changes too late to stop a second submit in the same moment.
  const inFlight = useRef(false);
  const textField = useRef<HTMLTextAreaElement>(null);
  const secretField = useRef<HTMLInputElement>(null);
  const asking = owner.secret === null || replacing;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current) return;
    const secret = asking ? entered.trim() : owner.secret!;
    if (asking) {
      // The field goes away; the focus must not go with it.
      if (document.activeElement === secretField.current) textField.current?.focus();
      owner.keep(secret);
      setEntered("");
      setReplacing(false);
    }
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
    if (outcome.kind === "wrong_secret" || outcome.kind === "unusable_secret") owner.forget();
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
      {asking && (
        <>
          <label htmlFor="secret">Owner secret</label>
          <input
            id="secret"
            ref={secretField}
            type="password"
            autoComplete="off"
            required
            value={entered}
            onChange={(event) => setEntered(event.target.value)}
          />
        </>
      )}
      <div className="actions">
        {/* Not `disabled`, which would drop the focus. */}
        <button type="submit" aria-disabled={sending}>
          {sending ? "Adding…" : "Add idea"}
        </button>
        {owner.secret !== null && (
          <button type="button" className="secondary" onClick={() => setReplacing(!replacing)}>
            {replacing ? "Keep current secret" : "Replace secret"}
          </button>
        )}
      </div>
      <p role="status">{result && resultMessage(result)}</p>
    </form>
  );
}
