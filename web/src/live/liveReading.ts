/** Data that is read again when it changes, never replaced by an older read. */

export interface Reading<T> {
  data: T | null; // the last that could be read
  failed: boolean; // whether the last read did not work
}

export class LiveReading<T> {
  readonly #read: () => Promise<T>;
  readonly #watchers = new Set<() => void>();
  #state: Reading<T> = { data: null, failed: false };
  #latest = 0;
  #reading = false;
  #outdated = false;

  constructor(read: () => Promise<T>) {
    this.#read = read;
  }

  readonly watch = (watcher: () => void): (() => void) => {
    this.#watchers.add(watcher);
    return () => this.#watchers.delete(watcher);
  };

  readonly state = (): Reading<T> => this.#state;

  /** Reads once more; after the running read, if there is one. */
  changed(): void {
    if (this.#reading) this.#outdated = true;
    else void this.#start();
  }

  /** Reads at once; what a running read brings is ignored. */
  readNow(): void {
    void this.#start();
  }

  retry(): void {
    this.#publish({ data: this.#state.data, failed: false });
    this.readNow();
  }

  async #start(): Promise<void> {
    const mine = ++this.#latest;
    this.#reading = true;
    this.#outdated = false;
    let next: Reading<T>;
    try {
      next = { data: await this.#read(), failed: false };
    } catch {
      next = { data: this.#state.data, failed: true };
    }
    if (mine !== this.#latest) return;
    this.#reading = false;
    this.#publish(next);
    if (this.#outdated) void this.#start();
  }

  #publish(state: Reading<T>): void {
    this.#state = state;
    for (const watcher of this.#watchers) watcher();
  }
}
