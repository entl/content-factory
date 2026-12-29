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

export interface InboxIdea extends Progress {
  slug: string;
  text: string | null;
  created_at: string;
}
