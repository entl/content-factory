import type { Decision } from "../factory/model";
import type { FactoryApi } from "../factory/ports";

/**
 * Every decision seen open since the page was opened, so that one stays on it
 * once it is decided.
 */
export class DecisionLog {
  readonly #api: FactoryApi;
  readonly #seen = new Map<number, Decision>();

  constructor(api: FactoryApi) {
    this.#api = api;
  }

  /** Reads what is open, and what became of those no longer listed. */
  async read(): Promise<Decision[]> {
    const open = await this.#api.decisions();
    open.forEach((decision) => this.record(decision));
    const listed = new Set(open.map(({ id }) => id));
    const gone = [...this.#seen.values()].filter(
      ({ id, answer }) => answer === null && !listed.has(id),
    );
    const decided = await Promise.all(gone.map(({ id }) => this.#api.decision(id)));
    decided.forEach((decision) => this.record(decision));
    return [...this.#seen.values()].sort((first, second) => first.id - second.id);
  }

  /** An answer is never taken back, so an older read cannot reopen a decision. */
  record(decision: Decision): void {
    const known = this.#seen.get(decision.id);
    if (known === undefined || known.answer === null) this.#seen.set(decision.id, decision);
  }
}
