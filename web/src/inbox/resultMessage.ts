import type { IdeaStatus } from "../factory/model";
import type { AddResult } from "../factory/ports";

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
      return "Wrong owner secret. Enter it again.";
    case "unusable_secret":
      return "Invalid owner secret: it holds characters that cannot be sent. Enter it again.";
    case "refused":
      return "The server refused. API_OWNER_SECRET may not be set on the server.";
    case "unreachable":
      return "The server is not reachable.";
    case "failed":
      return `The idea could not be added: ${result.detail}`;
  }
}
