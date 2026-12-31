/** What the pages need from outside. */

import type {
  AnswerResult,
  Board,
  Decision,
  Design,
  DesignJob,
  Draft,
  IdeaStatus,
  InboxIdea,
  MaterialListing,
  ResearchStatus,
  Trends,
  Verdict,
} from "./model";
import type { Usage } from "./usage";

/** Why a write did not happen. */
export type WriteFailure =
  | { kind: "wrong_secret" }
  | { kind: "unusable_secret" }
  | { kind: "refused" }
  | { kind: "unreachable" }
  | { kind: "failed"; detail: string };

export type AddResult =
  | { kind: "added" }
  | { kind: "known"; status: IdeaStatus }
  | { kind: "conflict" }
  | { kind: "invalid"; detail: string }
  | WriteFailure;

export type AnswerOutcome = { kind: "answered"; result: AnswerResult } | WriteFailure;
export type ConfirmOutcome = { kind: "confirmed" } | WriteFailure;

export type DesignOutcome = { kind: "started" } | WriteFailure;
export type AnalysisOutcome = { kind: "requested" } | WriteFailure;

export interface FactoryApi {
  board(): Promise<Board>;
  inbox(): Promise<InboxIdea[]>;
  usage(): Promise<Usage>;
  /** The design library, by display name. */
  designs(): Promise<Design[]>;
  /** Where a picture is, for an element that loads it itself. */
  designPictureUrl(designId: string, pictureId: number): string;
  trends(): Promise<Trends>;
  research(): Promise<ResearchStatus>;
  /** Never rejects. */
  requestAnalysis(secret: string): Promise<AnalysisOutcome>;
  /** The unfinished ones first. */
  designJobs(): Promise<DesignJob[]>;
  /** Never rejects. */
  createDesign(slug: string, secret: string): Promise<DesignOutcome>;
  /** Says what became of it; never rejects. */
  addIdea(text: string, secret: string): Promise<AddResult>;
  /** The open ones. */
  decisions(): Promise<Decision[]>;
  decision(id: number): Promise<Decision>;
  material(decisionId: number): Promise<MaterialListing>;
  /** Where a listed material file is, for an element that loads it itself. */
  materialUrl(decisionId: number, path: string): string;
  materialText(decisionId: number, path: string): Promise<string>;
  /** `instructions` go with `request_changes` only. Never rejects. */
  answer(
    decisionId: number,
    verdict: Verdict,
    instructions: string | null,
    secret: string,
  ): Promise<AnswerOutcome>;
  unconfirmedDrafts(): Promise<Draft[]>;
  /** Never rejects. */
  confirmDraft(publicationId: number, secret: string): Promise<ConfirmOutcome>;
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
