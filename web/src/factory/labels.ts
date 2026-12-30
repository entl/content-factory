/** The one place that names steps, statuses and worker states for people. */

import type {
  AnswerChannel,
  Decision,
  DecisionKind,
  DesignStep,
  EpisodeStatus,
  SerialStatus,
  Step,
  StepRun,
  StepStatus,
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

export const DESIGN_STEP_LABELS: Record<DesignStep, string> = {
  specification: "Specification",
  kit: "Kit",
  demo: "Demo stills",
  comparison: "Comparison",
  approval: "Approval",
  publishing: "Publishing the design",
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
export function rejectConsequence({ episode_id, serial_id, step_run_id }: Decision): string {
  // No step of an idea asked: a design job or the trend analysis did.
  if (step_run_id === null) return "Reject does what the text above says.";
  if (episode_id !== null) return "Reject drops this episode and the later ones not yet sent.";
  if (serial_id !== null) return "Reject drops the whole serial.";
  return "Reject drops the idea.";
}

export function openDecisionsLabel(count: number): string {
  return `${count} open ${count === 1 ? "decision" : "decisions"}`;
}
