/** What the pages need from outside. */

import type { Board, IdeaStatus, InboxIdea } from "./model";
import type { Usage } from "./usage";

export type AddResult =
  | { kind: "added" }
  | { kind: "known"; status: IdeaStatus }
  | { kind: "conflict" }
  | { kind: "invalid"; detail: string }
  | { kind: "wrong_secret" }
  | { kind: "unusable_secret" }
  | { kind: "refused" }
  | { kind: "unreachable" }
  | { kind: "failed"; detail: string };

export interface FactoryApi {
  board(): Promise<Board>;
  inbox(): Promise<InboxIdea[]>;
  usage(): Promise<Usage>;
  /** Says what became of it; never rejects. */
  addIdea(text: string, secret: string): Promise<AddResult>;
}

export interface SecretStore {
  load(): string | null;
  save(secret: string): void;
  clear(): void;
}

/** The part of `EventSource` that is used. */
export interface EventStream {
  readonly readyState: number;
  addEventListener(type: "open" | "changed" | "error", listener: () => void): void;
  close(): void;
}
