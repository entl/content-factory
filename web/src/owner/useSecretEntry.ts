import { useRef, useState } from "react";
import { useOwnerSecret } from "./useOwnerSecret";

/** Asks for the owner secret when the tab has none, for every write of one page. */
export function useSecretEntry() {
  const owner = useOwnerSecret();
  const [entered, setEntered] = useState("");
  const [replacing, setReplacing] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const asking = owner.secret === null || replacing;

  return {
    asking,
    replacing,
    stored: owner.secret !== null,
    entered,
    attach: (element: HTMLInputElement | null) => {
      field.current = element;
    },
    focus: () => field.current?.focus(),
    enter: setEntered,
    toggleReplacing: () => setReplacing(!replacing),
    /**
     * The secret to send with, keeping a newly typed one; null when none was typed.
     * The field then goes away, so a focus on it moves to `next`.
     */
    take(next?: HTMLElement | null): string | null {
      if (!asking) return owner.secret;
      const typed = entered.trim();
      if (typed === "") return null;
      if (document.activeElement === field.current) next?.focus();
      owner.keep(typed);
      setEntered("");
      setReplacing(false);
      return typed;
    },
    /** Forgets a secret that a write showed to be of no use. */
    judge(outcome: { kind: string }): void {
      if (outcome.kind === "wrong_secret" || outcome.kind === "unusable_secret") owner.forget();
    },
  };
}

export type SecretEntry = ReturnType<typeof useSecretEntry>;
