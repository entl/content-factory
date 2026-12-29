/** What `GET /api/usage` answers, as `api/usage_views.py` defines it. */

import type { Step } from "./model";

export type AgentOutcome =
  | "success"
  | "invalid_result"
  | "timeout"
  | "plan_limit"
  | "not_signed_in"
  | "other_error";

export interface AgentRun {
  started_at: string;
  role: string;
  model: string;
  attempt: number;
  duration_seconds: number;
  outcome: AgentOutcome;
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface RunTotals {
  runs: number;
  outcomes: Partial<Record<AgentOutcome, number>>;
  duration_seconds: number;
  input_tokens: number | null;
  output_tokens: number | null;
  runs_without_tokens: number;
}

export interface RunRecords {
  runs: AgentRun[];
  totals: RunTotals;
  skipped_lines: number;
}

export interface PlanWait {
  step: Step;
  waits_until: string;
}

/** A null figure could not be read. */
export interface Usage {
  month: string; // YYYY-MM, UTC
  claude: { records: RunRecords | null; waits: PlanWait[] };
  elevenlabs: { used: number | null; limit: number | null; left: number | null };
  disk: { free_bytes: number; total_bytes: number } | null;
}
