import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { rejectConsequence } from "../factory/labels";
import type { AnswerResult, Decision, Verdict } from "../factory/model";
import type { WriteFailure } from "../factory/ports";
import { useServices } from "../live/services";
import { failureMessage } from "../owner/failureMessage";
import { SECRET_NEEDED, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Notice } from "../ui/Notice";
import { DesignChoice } from "./DesignChoice";

const MAX_COMMENT = 4000; // as the API has it

const VARIANTS: Record<Verdict, "default" | "outline" | "destructive"> = {
  approve: "default",
  request_changes: "outline",
  reject: "destructive",
};

interface Props {
  decision: Decision;
  secret: SecretEntry;
  onAnswered: (result: AnswerResult) => void;
}

export function AnswerForm({ decision, secret, onAnswered }: Props) {
  const { api } = useServices();
  const [comment, setComment] = useState("");
  const [blank, setBlank] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [design, setDesign] = useState<string | null>(null);
  // State changes too late to stop a second click in the same moment.
  const inFlight = useRef(false);
  const commentField = useRef<HTMLTextAreaElement>(null);
  const { id, subject } = decision;
  const ids = {
    comment: `comment-${id}`,
    hint: `comment-hint-${id}`,
    blank: `comment-blank-${id}`,
    reject: `reject-${id}`,
  };

  async function send(verdict: Verdict) {
    if (inFlight.current) return;
    const instructions = verdict === "request_changes" ? comment.trim() : null;
    setBlank(instructions === "");
    setProblem(null);
    if (instructions === "") {
      commentField.current?.focus();
      return;
    }
    const taken = secret.take();
    if (taken === null) {
      setProblem(SECRET_NEEDED);
      return;
    }
    inFlight.current = true;
    setSending(true);
    const chosen = verdict === "approve" ? design : null;
    const outcome = await api.answer(id, verdict, instructions, taken, chosen);
    inFlight.current = false;
    setSending(false);
    secret.judge(outcome);
    if (outcome.kind === "answered") onAnswered(outcome.result);
    else setProblem(problemOf(outcome));
  }

  const button = (verdict: Verdict, label: string, describedBy?: string) => (
    // Not `disabled`, which would drop the focus.
    <Button
      type="button"
      variant={VARIANTS[verdict]}
      aria-label={`${label}: ${subject}`}
      aria-describedby={describedBy}
      aria-disabled={sending}
      onClick={() => void send(verdict)}
    >
      {label}
    </Button>
  );

  return (
    <div className="flex flex-col gap-3 border-t pt-4">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={ids.comment}>
          Comment <span className="sr-only">on {subject}</span>
        </Label>
        <Hint id={ids.hint}>Goes with Request changes only.</Hint>
        <Textarea
          id={ids.comment}
          ref={commentField}
          rows={3}
          maxLength={MAX_COMMENT}
          readOnly={sending}
          aria-invalid={blank}
          aria-describedby={blank ? `${ids.hint} ${ids.blank}` : ids.hint}
          value={comment}
          onChange={(event) => {
            setComment(event.target.value);
            setBlank(false);
          }}
        />
      </div>
      {blank && (
        <Notice tone="error" role="alert" id={ids.blank}>
          <p>Say what to change.</p>
        </Notice>
      )}
      {decision.kind === "approval" && (
        <DesignChoice decisionId={id} subject={subject} design={design} onChoose={setDesign} />
      )}
      <div className="flex flex-wrap gap-2">
        {button("approve", design === null ? "Approve" : "Rewrite vision for this design")}
        {button("request_changes", "Request changes")}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {button("reject", "Reject", ids.reject)}
        <Hint id={ids.reject}>{rejectConsequence(decision)}</Hint>
      </div>
      <p role="status" className="text-sm font-medium empty:-mt-3">
        {sending ? "Sending…" : problem}
      </p>
    </div>
  );
}

function problemOf(failure: WriteFailure): string {
  return failure.kind === "failed"
    ? `The answer could not be sent: ${failure.detail}`
    : failureMessage(failure);
}
