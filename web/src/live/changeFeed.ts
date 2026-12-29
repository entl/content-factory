/** The one event stream of a tab. */

import type { EventStream } from "../factory/ports";

const CLOSED = 2; // `EventSource.CLOSED`: the browser does not try again
export const RETRY_MS = 3000;

export type Connection = "ok" | "lost" | "restored";

export interface ChangeListener {
  changed(): void;
  /** The first news after the stream was lost; anything may have been missed. */
  reconnected(): void;
}

export class ChangeFeed {
  readonly #open: () => EventStream;
  readonly #retryMs: number;
  readonly #listeners = new Set<ChangeListener>();
  readonly #watchers = new Set<() => void>();
  #stream: EventStream | null = null;
  #retry: ReturnType<typeof setTimeout> | undefined;
  #connection: Connection = "ok";
  #missed = false;

  constructor(open: () => EventStream, retryMs: number = RETRY_MS) {
    this.#open = open;
    this.#retryMs = retryMs;
  }

  /** Listens until the returned function is called. */
  start(): () => void {
    this.#connect();
    return () => {
      clearTimeout(this.#retry);
      this.#stream?.close();
      this.#stream = null;
    };
  }

  subscribe(listener: ChangeListener): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  readonly watchConnection = (watcher: () => void): (() => void) => {
    this.#watchers.add(watcher);
    return () => this.#watchers.delete(watcher);
  };

  readonly connection = (): Connection => this.#connection;

  #connect(): void {
    const stream = this.#open();
    this.#stream = stream;
    stream.addEventListener("open", () => {
      if (this.#connection === "lost") this.#become("restored");
    });
    stream.addEventListener("changed", () => this.#tell());
    stream.addEventListener("error", () => {
      this.#missed = true;
      this.#become("lost");
      if (stream.readyState !== CLOSED) return; // the browser reconnects
      stream.close();
      clearTimeout(this.#retry);
      this.#retry = setTimeout(() => this.#connect(), this.#retryMs);
    });
  }

  #tell(): void {
    const missed = this.#missed;
    this.#missed = false;
    if (this.#connection === "lost") this.#become("restored");
    for (const listener of this.#listeners) {
      if (missed) listener.reconnected();
      else listener.changed();
    }
  }

  #become(connection: Connection): void {
    this.#connection = connection;
    for (const watcher of this.#watchers) watcher();
  }
}
