import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { InboxIdea } from "../factory/model";
import type { WriteFailure } from "../factory/ports";
import { useServices } from "../live/services";
import { failureMessage } from "../owner/failureMessage";
import { SECRET_NEEDED, type SecretEntry } from "../owner/useSecretEntry";
import { DesignState } from "./DesignState";

interface Props {
  idea: InboxIdea;
  secret: SecretEntry;
  onStarted: () => void;
}

/** The idea's design job, and the button that starts one. */
export function IdeaDesign({ idea, secret, onStarted }: Props) {
  const { api } = useServices();
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // State changes too late to stop a second click in the same moment.
  const inFlight = useRef(false);
  const region = useRef<HTMLDivElement>(null);
  const job = idea.design_job;
  const startable = idea.design_brief && (job === null || job.status === "rejected");
  if (job === null && !startable) return null;

  async function create() {
    if (inFlight.current) return;
    const taken = secret.take();
    if (taken === null) {
      setProblem(SECRET_NEEDED);
      return;
    }
    inFlight.current = true;
    setSending(true);
    setProblem(null);
    const outcome = await api.createDesign(idea.slug, taken);
    inFlight.current = false;
    setSending(false);
    secret.judge(outcome);
    if (outcome.kind !== "started") {
      setProblem(problemOf(outcome));
      return;
    }
    // The button that had the focus is about to go.
    region.current?.focus();
    onStarted();
  }

  return (
    <div ref={region} tabIndex={-1} className="flex flex-col items-start gap-2 text-sm">
      {job !== null && <DesignState job={job} />}
      {startable && (
        // Not `disabled`, which would drop the focus.
        <Button
          type="button"
          variant="outline"
          aria-label={`Create design: ${idea.slug}`}
          aria-disabled={sending}
          onClick={() => void create()}
        >
          {sending ? "Creating…" : "Create design"}
        </Button>
      )}
      <p role="status" className="font-medium empty:-mt-2">
        {problem}
      </p>
    </div>
  );
}

function problemOf(failure: WriteFailure): string {
  return failure.kind === "failed"
    ? `The design could not be started: ${failure.detail}`
    : failureMessage(failure);
}
