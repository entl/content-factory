/** The one place that names steps, statuses and worker states for people. */

import type {
  AnswerChannel,
  Decision,
  DecisionKind,
  DesignEntryStatus,
  DesignStep,
  EpisodeStatus,
  SerialStatus,
  Step,
  StepRun,
  StepStatus,
  TrendStage,
  Verdict,
  WorkerState,
} from "./model";

export const STEP_LABELS: Record<Step, string> = {
  idea: "Idea",
  safety_check: "Safety check",
  vision: "Vision",
  script: "Script",
  voice: "Voice",
  sfx: "Sound effects",
  animation: "Animation",
  post_production: "Post-production",
  final_review: "Final review",
  publishing: "Publishing",
};

export const STEP_STATUS_LABELS: Record<StepStatus, string> = {
  running: "Running",
  waiting: "Waiting",
  succeeded: "Succeeded",
  failed: "Failed",
};

export const SERIAL_STATUS_LABELS: Record<SerialStatus, string> = {
  vision: "Vision",
  production: "In production",
  finished: "Finished",
  dropped: "Dropped",
};

export const EPISODE_STATUS_LABELS: Record<EpisodeStatus, string> = {
  pending: "Pending",
  production: "In production",
  approved: "Approved",
  draft_sent: "Draft sent",
  published: "Published",
  dropped: "Dropped",
};

export const WORKER_NOTICES: Record<WorkerState, string | null> = {
  running: null,
  stopped: "The pipeline worker has stopped. Start serve again to run steps.",
  not_connected: "serve runs with --api-only here, so no steps run.",
};

export const TREND_STAGE_LABELS: Record<TrendStage, string> = {
  rising: "Rising",
  peak: "Peak",
  fading: "Fading",
};

export const DESIGN_STEP_LABELS: Record<DesignStep, string> = {
  specification: "Specification",
  review: "Text approval",
  kit: "Kit",
  demo: "Demo stills",
  comparison: "Comparison",
  approval: "Approval",
  publishing: "Publishing the design",
};

export const DESIGN_ENTRY_STATUS_LABELS: Record<DesignEntryStatus, string> = {
  proposed: "Proposed",
  being_made: "Being made",
  ready: "Ready",
  archived: "Archived",
};

export function stepRunLabel(run: StepRun): string {
  return `${STEP_LABELS[run.step]}, round ${run.round}: ${STEP_STATUS_LABELS[run.status]}`;
}

export const KIND_LABELS: Record<DecisionKind, string> = {
  approval: "Approval",
  escalation: "Escalation",
};

export const VERDICT_LABELS: Record<Verdict, string> = {
  approve: "Approved",
  reject: "Rejected",
  request_changes: "Changes requested",
};

export const CHANNEL_LABELS: Record<AnswerChannel, string> = {
  telegram: "in Telegram",
  ui: "in the web UI",
};

/** What Reject drops; the decision's ids say it, as the pipeline reads them. */
export function rejectConsequence({
  episode_id,
  serial_id,
  step_run_id,
  subject,
}: Decision): string {
  // No step of an idea and no serial asked: the trend analysis or a design job did.
  if (step_run_id === null && serial_id === null) {
    return subject === "Trend analysis"
      ? "Reject does nothing until the next scheduled analysis."
      : "Reject ends the design job.";
  }
  if (episode_id !== null) return "Reject drops this episode and the later ones not yet sent.";
  if (serial_id !== null) return "Reject drops the whole serial.";
  return "Reject drops the idea.";
}

export function openDecisionsLabel(count: number): string {
  return `${count} open ${count === 1 ? "decision" : "decisions"}`;
}
