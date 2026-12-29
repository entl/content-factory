/** A made-up server and event stream, and the app running on them. */

import { act, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { HttpApi } from "../src/adapters/httpApi";
import { SessionSecrets } from "../src/adapters/sessionSecrets";
import { App } from "../src/App";
import type { Board, Episode, InboxIdea, Serial, StepRun } from "../src/factory/model";
import type { EventStream } from "../src/factory/ports";
import type { AgentRun, RunRecords, Usage } from "../src/factory/usage";
import { ChangeFeed } from "../src/live/changeFeed";

export interface Sent {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: string | null;
}

type Answer = () => Promise<Response>;

export const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status });

/** A response that comes when the test says so. */
export function held() {
  let release!: (response: Response) => void;
  const response = new Promise<Response>((resolve) => (release = resolve));
  return { answer: () => response, release: (body: unknown, status = 200) => release(json(body, status)) };
}

export class FakeServer {
  board: Board = { worker: "running", serials: [] };
  inbox: InboxIdea[] = [];
  usage: Usage = usage();
  readonly sent: Sent[] = [];
  readonly #next = new Map<string, Answer[]>();

  /** Answers the next such request in another way. */
  next(
    request: "GET /api/board" | "GET /api/inbox" | "GET /api/usage" | "POST /api/inbox",
    answer: Answer,
  ): void {
    this.#next.set(request, [...(this.#next.get(request) ?? []), answer]);
  }

  count(request: string): number {
    return this.sent.filter(({ method, url }) => `${method} ${url}` === request).length;
  }

  readonly fetch: typeof fetch = (input, init) => {
    const method = init?.method ?? "GET";
    const url = String(input);
    this.sent.push({
      method,
      url,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: (init?.body ?? null) as string | null,
    });
    const special = this.#next.get(`${method} ${url}`)?.shift();
    if (special) return special();
    if (method === "POST") return Promise.resolve(json({ slug: "a-p", status: "inbox" }, 201));
    if (url === "/api/usage") return Promise.resolve(json(this.usage));
    return Promise.resolve(json(url === "/api/board" ? this.board : this.inbox));
  };
}

export class FakeStream implements EventStream {
  readyState = 0;
  closed = false;
  readonly #listeners = new Map<string, (() => void)[]>();

  addEventListener(type: string, listener: () => void): void {
    this.#listeners.set(type, [...(this.#listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed = true;
    this.readyState = 2;
  }

  emit(type: "open" | "changed" | "error", readyState = 1): void {
    this.readyState = readyState;
    act(() => this.#listeners.get(type)?.forEach((listener) => listener()));
  }
}

export function start(path = "/", server = new FakeServer(), retryMs = 10) {
  const streams: FakeStream[] = [];
  const changes = new ChangeFeed(() => {
    const stream = new FakeStream();
    streams.push(stream);
    return stream;
  }, retryMs);
  const services = {
    api: new HttpApi(server.fetch),
    secrets: new SessionSecrets(sessionStorage),
    changes,
  };
  render(
    <MemoryRouter initialEntries={[path]}>
      <App services={services} />
    </MemoryRouter>,
  );
  const stream = () => streams.at(-1)!;
  return { server, streams, stream };
}

export const stepRun = (changes: Partial<StepRun> = {}): StepRun => ({
  id: 1,
  step: "vision",
  round: 1,
  status: "running",
  started_at: "2030-01-01T10:00:00Z",
  finished_at: null,
  waiting_reason: null,
  waits_until: null,
  ...changes,
});

export const episode = (changes: Partial<Episode> = {}): Episode => ({
  number: 1,
  status: "pending",
  current_step: null,
  activity: [],
  waiting: null,
  ...changes,
});

export const serial = (changes: Partial<Serial> = {}): Serial => ({
  slug: "fox-p",
  status: "production",
  design_id: "v6",
  current_step: null,
  activity: [],
  waiting: null,
  episodes: [],
  ...changes,
});

export const idea = (changes: Partial<InboxIdea> = {}): InboxIdea => ({
  slug: "fox-p",
  text: "A fox who keeps a lighthouse",
  created_at: "2030-01-01T10:00:00Z",
  current_step: null,
  activity: [],
  waiting: null,
  ...changes,
});

export const agentRun = (changes: Partial<AgentRun> = {}): AgentRun => ({
  started_at: "2030-01-01T10:00:00Z",
  role: "director",
  model: "opus",
  attempt: 1,
  duration_seconds: 75,
  outcome: "success",
  input_tokens: 321,
  output_tokens: 4,
  ...changes,
});

export const records = (runs: AgentRun[] = [], changes: Partial<RunRecords> = {}): RunRecords => ({
  runs,
  totals: {
    runs: runs.length,
    outcomes: runs.length ? { success: runs.length } : {},
    duration_seconds: 75 * runs.length,
    input_tokens: runs.length ? 321 : null,
    output_tokens: runs.length ? 4 : null,
    runs_without_tokens: 0,
  },
  skipped_lines: 0,
  ...changes,
});

export const usage = (changes: Partial<Usage> = {}): Usage => ({
  month: "2030-01",
  claude: { records: records(), waits: [] },
  elevenlabs: { used: 0, limit: 1000, left: 1000 },
  disk: { free_bytes: 5 * 1024 ** 3, total_bytes: 100 * 1024 ** 3 },
  ...changes,
});
