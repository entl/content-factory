import { useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type { WriteFailure } from "../factory/ports";
import { useServices } from "../live/services";
import { failureMessage } from "../owner/failureMessage";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { SECRET_NEEDED, useSecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";

interface Props {
  /** Whether an analysis is asked for and has not ended. */
  unfinished: boolean;
  onAnswered: () => void;
}

export function RunAnalysis({ unfinished, onAnswered }: Props) {
  const { api } = useServices();
  const secret = useSecretEntry();
  const [sending, setSending] = useState(false);
  const [report, setReport] = useState<string | null>(null);
  // State changes too late to stop a second submit in the same moment.
  const inFlight = useRef(false);
  const button = useRef<HTMLButtonElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current || unfinished) return;
    const taken = secret.take(button.current);
    if (taken === null) {
      setReport(SECRET_NEEDED);
      return;
    }
    inFlight.current = true;
    setSending(true);
    setReport(null);
    const outcome = await api.requestAnalysis(taken);
    inFlight.current = false;
    setSending(false);
    secret.judge(outcome);
    if (outcome.kind !== "requested") setReport(problemOf(outcome));
    onAnswered();
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="flex flex-col items-start gap-2">
      {!unfinished && <SecretField entry={secret} />}
      <div className="flex flex-wrap gap-2">
        {/* Not `disabled`, which would drop the focus. */}
        <Button ref={button} type="submit" aria-disabled={sending || unfinished}>
          {sending ? "Asking…" : "Run analysis now"}
        </Button>
        {!unfinished && <ReplaceSecretButton entry={secret} />}
      </div>
      <Hint>An analysis uses the Claude plan.</Hint>
      <p role="status" className="text-sm font-medium empty:-mt-2">
        {report}
      </p>
    </form>
  );
}

function problemOf(failure: WriteFailure): string {
  return failure.kind === "failed"
    ? `The analysis was not requested: ${failure.detail}`
    : failureMessage(failure);
}
