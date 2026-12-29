import { useEffect, useRef, useState } from "react";
import { CHANNEL_LABELS, KIND_LABELS, VERDICT_LABELS } from "../factory/labels";
import type { AnswerResult, Decision } from "../factory/model";
import type { SecretEntry } from "../owner/useSecretEntry";
import { LocalTime } from "../ui/LocalTime";
import { AnswerForm } from "./AnswerForm";
import { Material } from "./Material";

interface Props {
  decision: Decision;
  secret: SecretEntry;
  onAnswered: (decision: Decision) => void;
}

export function DecisionCard({ decision, secret, onAnswered }: Props) {
  // Known before the next read, which may also fail.
  const [reply, setReply] = useState<AnswerResult | null>(null);
  const shown = reply?.decision ?? decision;
  const outcome = useRef<HTMLDivElement>(null);
  // The buttons that had the focus are gone.
  useEffect(() => {
    if (reply !== null) outcome.current?.focus();
  }, [reply]);

  return (
    <li className="card">
      <h3>{shown.subject}</h3>
      <p className="muted">
        {KIND_LABELS[shown.kind]}, opened <LocalTime value={shown.created_at} />
      </p>
      <p>{shown.reason}</p>
      <Material decision={shown} />
      {shown.answer === null && (
        <AnswerForm
          decision={shown}
          secret={secret}
          onAnswered={(result) => {
            setReply(result);
            onAnswered(result.decision);
          }}
        />
      )}
      {/* The region stays, so that screen readers hear what appears in it. */}
      <div ref={outcome} role="status" tabIndex={-1}>
        {shown.answer !== null && (
          <Outcome decision={shown} cameSecond={reply?.recorded === false} />
        )}
      </div>
    </li>
  );
}

function Outcome({ decision, cameSecond }: { decision: Decision; cameSecond: boolean }) {
  const { answer, answered_via: channel, instructions } = decision;
  return (
    <div className="notice">
      {cameSecond && <p>It was decided before your answer arrived. This answer came first:</p>}
      <p>
        Decided: {VERDICT_LABELS[answer!]} {CHANNEL_LABELS[channel!]}.
      </p>
      {instructions !== null && <p className="idea-text">Comment: {instructions}</p>}
    </div>
  );
}
