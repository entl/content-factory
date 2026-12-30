import { CircleCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { Card } from "@/components/ui/card";
import { CHANNEL_LABELS, KIND_LABELS, VERDICT_LABELS } from "../factory/labels";
import type { AnswerResult, Decision } from "../factory/model";
import type { SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { LocalTime } from "../ui/LocalTime";
import { Notice } from "../ui/Notice";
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

  // A link to this decision, such as a design job's, brings it into view.
  const anchor = `decision-${decision.id}`;
  const linked = useLocation().hash === `#${anchor}`;
  const item = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (linked) item.current?.focus();
  }, [linked]);

  return (
    <li id={anchor} ref={item} tabIndex={linked ? -1 : undefined}>
      <Card>
        <div className="flex flex-col gap-1">
          <h3>{shown.subject}</h3>
          <Hint>
            {KIND_LABELS[shown.kind]}, opened <LocalTime value={shown.created_at} />
          </Hint>
        </div>
        <p className="whitespace-pre-line">{shown.reason}</p>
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
        <div ref={outcome} role="status" tabIndex={-1} className="empty:-mt-4">
          {shown.answer !== null && (
            <Outcome decision={shown} cameSecond={reply?.recorded === false} />
          )}
        </div>
      </Card>
    </li>
  );
}

function Outcome({ decision, cameSecond }: { decision: Decision; cameSecond: boolean }) {
  const { answer, answered_via: channel, instructions } = decision;
  return (
    <Notice tone="info" icon={CircleCheck}>
      {cameSecond && <p>It was decided before your answer arrived. This answer came first:</p>}
      <p>
        Decided: {VERDICT_LABELS[answer!]} {CHANNEL_LABELS[channel!]}.
      </p>
      {instructions !== null && <p className="whitespace-pre-wrap">Comment: {instructions}</p>}
    </Notice>
  );
}
