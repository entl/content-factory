import type { WriteFailure } from "../factory/ports";

/** What went wrong with a write; a `failed` one is worded by whoever sent it. */
export function failureMessage(failure: Exclude<WriteFailure, { kind: "failed" }>): string {
  switch (failure.kind) {
    case "wrong_secret":
      return "Wrong owner secret. Enter it again.";
    case "unusable_secret":
      return "Invalid owner secret: it holds characters that cannot be sent. Enter it again.";
    case "refused":
      return "The server refused. API_OWNER_SECRET may not be set on the server.";
    case "unreachable":
      return "The server is not reachable.";
  }
}
