/** What the pages need from outside. */

import type {
  AnswerResult,
  Board,
  Decision,
  Design,
  DesignJob,
  DesignProposal,
  Draft,
  IdeaStatus,
  InboxIdea,
  MaterialListing,
  ResearchStatus,
  Trends,
  Verdict,
  VisionChoice,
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

export type ChangeOutcome = { kind: "changed" } | WriteFailure;

/** The owner's changes of the design library. None of them rejects. */
export interface LibraryWrites {
  proposeDesign(proposal: DesignProposal, secret: string): Promise<ChangeOutcome>;
  /** A blank description removes it. */
  renameDesign(
    designId: string,
    name: string,
    description: string,
    secret: string,
  ): Promise<ChangeOutcome>;
  addDesignPicture(designId: string, picture: Blob, secret: string): Promise<ChangeOutcome>;
  replaceDesignPicture(
    designId: string,
    pictureId: number,
    picture: Blob,
    secret: string,
  ): Promise<ChangeOutcome>;
  archiveDesign(designId: string, secret: string): Promise<ChangeOutcome>;
  restoreDesign(designId: string, secret: string): Promise<ChangeOutcome>;
  /** Starts the design job of a proposed design, which uses the Claude plan. */
  buildDesign(designId: string, secret: string): Promise<ChangeOutcome>;
}

export interface FactoryApi extends LibraryWrites {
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
  /** Null unless the decision approves a vision. */
  decisionDesigns(decisionId: number): Promise<VisionChoice | null>;
  material(decisionId: number): Promise<MaterialListing>;
  /** Where a listed material file is, for an element that loads it itself. */
  materialUrl(decisionId: number, path: string): string;
  materialText(decisionId: number, path: string): Promise<string>;
  /**
   * `instructions` go with `request_changes` only, and `design` with `approve`:
   * another design than the vision's. Never rejects.
   */
  answer(
    decisionId: number,
    verdict: Verdict,
    instructions: string | null,
    secret: string,
    design?: string | null,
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
