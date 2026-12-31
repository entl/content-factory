import { useRef, useState } from "react";
import type { ChangeOutcome } from "../factory/ports";
import { failureMessage } from "./failureMessage";
import { SECRET_NEEDED, type SecretEntry } from "./useSecretEntry";

/** One control's writes: one at a time, with what went wrong. */
export function useOwnerWrite(secret: SecretEntry, failed: string) {
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // State changes too late to stop a second click in the same moment.
  const inFlight = useRef(false);

  /** Whether the change was made. */
  async function write(send: (secret: string) => Promise<ChangeOutcome>): Promise<boolean> {
    if (inFlight.current) return false;
    const taken = secret.take();
    if (taken === null) {
      setProblem(SECRET_NEEDED);
      return false;
    }
    inFlight.current = true;
    setSending(true);
    setProblem(null);
    const outcome = await send(taken);
    inFlight.current = false;
    setSending(false);
    secret.judge(outcome);
    if (outcome.kind === "changed") return true;
    setProblem(
      outcome.kind === "failed" ? `${failed}: ${outcome.detail}` : failureMessage(outcome),
    );
    return false;
  }

  return { write, sending, problem };
}

export type OwnerWrite = ReturnType<typeof useOwnerWrite>;
