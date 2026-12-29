import type { AgentOutcome } from "../factory/usage";

export const OUTCOME_LABELS: Record<AgentOutcome, string> = {
  success: "Succeeded",
  invalid_result: "Invalid result",
  timeout: "Timed out",
  plan_limit: "Plan limit reached",
  not_signed_in: "Not signed in",
  other_error: "Failed",
};
