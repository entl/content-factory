/** What the API answers, as `src/content_factory/api/views.py` defines it. */

export type WorkerState = "running" | "stopped" | "not_connected";
export type SerialStatus = "vision" | "production" | "finished" | "dropped";
export type EpisodeStatus =
  | "pending"
  | "production"
  | "approved"
  | "draft_sent"
  | "published"
  | "dropped";
export type StepStatus = "running" | "waiting" | "succeeded" | "failed";
export type Step =
  | "idea"
  | "safety_check"
  | "vision"
  | "script"
  | "voice"
  | "sfx"
  | "animation"
  | "post_production"
  | "final_review"
  | "publishing";
export type IdeaStatus = "inbox" | "started" | "dropped";

export interface StepRun {
  id: number;
  step: Step;
  round: number;
  status: StepStatus;
  started_at: string;
  finished_at: string | null;
  waiting_reason: string | null;
  waits_until: string | null;
}

export type Waiting =
  | { kind: "decision"; decision_id: number; subject: string }
  | { kind: "step"; waiting_reason: string | null; waits_until: string | null }
  | { kind: "design"; design: string }
  | { kind: "paused" };

export interface Progress {
  current_step: StepRun | null;
  activity: StepRun[];
  waiting: Waiting | null;
}

export interface Episode extends Progress {
  number: number;
  status: EpisodeStatus;
}

export interface Serial extends Progress {
  slug: string;
  status: SerialStatus;
  design_id: string | null;
  episodes: Episode[];
}

export interface Board {
  worker: WorkerState;
  serials: Serial[];
}

export type DecisionKind = "approval" | "escalation";
export type Verdict = "approve" | "reject" | "request_changes";
export type AnswerChannel = "telegram" | "ui";

/** A question for the owner. The answer fields are null while it is open. */
export interface Decision {
  id: number;
  kind: DecisionKind;
  subject: string;
  reason: string;
  material: string | null;
  step_run_id: number | null;
  serial_id: number | null;
  episode_id: number | null;
  created_at: string;
  answer: Verdict | null;
  instructions: string | null;
  answered_via: AnswerChannel | null;
}

export interface AnswerResult {
  decision: Decision;
  /** False: an earlier answer stands. */
  recorded: boolean;
}

export interface MaterialFile {
  path: string;
  size: number;
  content_type: string | null; // null: of a type that is not served
}

export interface MaterialListing {
  state: "none" | "missing" | "empty" | "found";
  files: MaterialFile[];
  truncated: boolean;
}

export interface Draft {
  publication_id: number;
  platform: string;
  serial_slug: string;
  episode_number: number;
}

export type IdeaOrigin = "owner" | "researcher";

export type DesignStatus = "ready" | "running" | "waiting" | "asking" | "approved" | "rejected";
export type DesignStep =
  | "specification"
  | "review"
  | "kit"
  | "demo"
  | "comparison"
  | "approval"
  | "publishing";

export interface DesignJob {
  id: number;
  name: string;
  idea_slug: string | null; // null: the job is for a design of the library
  design_id: string | null; // of the library
  status: DesignStatus;
  step: DesignStep;
  round: number;
  waiting_for: "production" | "plan" | "owner" | null; // null: nothing
  waits_until: string | null;
  decision_id: number | null;
}

export interface InboxIdea extends Progress {
  slug: string;
  origin: IdeaOrigin;
  text: string | null;
  created_at: string;
  design_brief: boolean;
  design_job: DesignJob | null;
  /** The proposed design that holds it back until it has a picture. */
  design_needs_image: string | null;
  trends: IdeaTrend[];
}

export type TrendState = "active" | "archived" | "not_found";

/** A trend an idea was made from. */
export interface IdeaTrend {
  id: string;
  name: string;
  state: TrendState;
}

export type TrendStage = "rising" | "peak" | "fading";

export interface Evidence {
  seen: string; // a date without a time
  address: string;
  text: string;
}

export interface TrendIdea {
  slug: string;
  status: IdeaStatus;
  serial_slug: string | null; // null: it was not started
}

export interface Trend {
  id: string;
  name: string;
  stage: TrendStage;
  last_seen: string; // a date without a time
  evidence: Evidence[];
  ideas: TrendIdea[];
}

export interface UnreadableTrend {
  name: string;
  archived: boolean;
  reason: string;
}

export interface Trends {
  active: Trend[];
  archived: Trend[];
  unreadable: UnreadableTrend[];
}

export interface UnfinishedAnalysis {
  status: "requested" | "running" | "waiting";
  origin: "owner" | "schedule";
  requested_at: string;
  waits_until: string | null;
}

export interface EndedAnalysis {
  status: "succeeded" | "failed";
  ended_at: string;
  failure_reason: string | null;
  decision_id: number | null;
  decision_open: boolean;
}

export interface Analysis {
  unfinished: UnfinishedAnalysis | null;
  last: EndedAnalysis | null;
  scheduled: boolean;
  next_due: string | null; // null: the schedule is off
  worker: WorkerState;
}

export interface SourceStatus {
  name: string;
  state: "off" | "failing" | "ok" | "not_checked" | "not_running";
  newest: string | null;
  next_due: string | null;
  missing_setting: string | null;
  failure: string | null;
}

export interface ResearchStatus {
  analysis: Analysis;
  sources: SourceStatus[];
}

export type DesignEntryStatus = "proposed" | "being_made" | "ready" | "archived";
export type PictureKind = "still" | "reference";

export interface DesignPicture {
  id: number;
  kind: PictureKind;
  /** The address of a reference. */
  source: string | null;
}

/** A design of the library. */
export interface Design {
  id: string;
  /** The id when it has no display name. */
  name: string;
  description: string | null;
  status: DesignEntryStatus;
  pictures: DesignPicture[];
  /** The addresses of its brief. */
  links: string[];
  /** The newest one that builds it. */
  job: DesignJob | null;
}

/** A design the owner describes to have it proposed. */
export interface DesignProposal {
  name: string;
  description: string;
  look: string;
  colours: string;
  lettering: string;
  motion: string;
  links: string[];
}

/** A design that may be chosen when approving a vision. */
export interface DesignOption {
  id: string;
  name: string;
  built: boolean;
  /** False: it has no picture to build it from. */
  available: boolean;
}

export interface VisionChoice {
  selected: string; // the design the vision is written for
  suggested: string | null; // by the researcher
  options: DesignOption[];
}
