import type { IdeaStatus } from "../factory/model";
import type { AddResult } from "../factory/ports";
import { failureMessage } from "../owner/failureMessage";

const KNOWN: Record<IdeaStatus, string> = {
  inbox: "This idea is already in the inbox.",
  started: "This idea was already started.",
  dropped: "This idea was dropped earlier.",
};

export function resultMessage(result: AddResult): string {
  switch (result.kind) {
    case "added":
      return "Idea added.";
    case "known":
      return KNOWN[result.status];
    case "conflict":
      return "Conflict: an idea file with this name holds another text.";
    case "invalid":
      return `The idea cannot be taken: ${result.detail}`;
    case "wrong_secret":
    case "unusable_secret":
    case "refused":
    case "unreachable":
      return failureMessage(result);
    case "failed":
      return `The idea could not be added: ${result.detail}`;
  }
}
