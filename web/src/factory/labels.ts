/** The one place that names steps, statuses and worker states for people. */

import type {
  EpisodeStatus,
  SerialStatus,
  Step,
  StepRun,
  StepStatus,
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
  not_connected: "No pipeline worker is connected, so no steps run.",
};

export function stepRunLabel(run: StepRun): string {
  return `${STEP_LABELS[run.step]}, round ${run.round}: ${STEP_STATUS_LABELS[run.status]}`;
}
