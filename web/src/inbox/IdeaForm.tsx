import { useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useServices } from "../live/services";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { SECRET_NEEDED, type SecretEntry } from "../owner/useSecretEntry";
import { resultMessage } from "./resultMessage";

interface Props {
  secret: SecretEntry;
  onAdded: () => void;
}

export function IdeaForm({ secret: secretEntry, onAdded }: Props) {
  const { api } = useServices();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [report, setReport] = useState<string | null>(null);
  // State changes too late to stop a second submit in the same moment.
  const inFlight = useRef(false);
  const textField = useRef<HTMLTextAreaElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current) return;
    const secret = secretEntry.take(textField.current);
    // `required` lets a secret of only blanks through.
    if (secret === null) {
      setReport(SECRET_NEEDED);
      return;
    }
    inFlight.current = true;
    setSending(true);
    setReport(null);
    const outcome = await api.addIdea(text, secret);
    inFlight.current = false;
    setSending(false);
    setReport(resultMessage(outcome));
    if (outcome.kind === "added" || outcome.kind === "known") {
      setText("");
      onAdded();
    }
    secretEntry.judge(outcome);
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-3">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="idea">New idea</Label>
        <Textarea
          id="idea"
          ref={textField}
          rows={4}
          required
          readOnly={sending}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      </div>
      <SecretField entry={secretEntry} />
      <div className="flex flex-wrap gap-2">
        {/* Not `disabled`, which would drop the focus. */}
        <Button type="submit" aria-disabled={sending}>
          {sending ? "Adding…" : "Add idea"}
        </Button>
        <ReplaceSecretButton entry={secretEntry} />
      </div>
      <p role="status" className="text-sm font-medium empty:-mt-3">
        {report}
      </p>
    </form>
  );
}
