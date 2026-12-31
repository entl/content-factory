/** A made-up server and event stream, and the app running on them. */

import { act, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { HttpApi } from "../src/adapters/httpApi";
import { SessionSecrets } from "../src/adapters/sessionSecrets";
import { App } from "../src/App";
import type {
  Board,
  Decision,
  Design,
  DesignJob,
  Draft,
  Episode,
  InboxIdea,
  MaterialListing,
  ResearchStatus,
  Serial,
  SourceStatus,
  StepRun,
  Trend,
  Trends,
  VisionChoice,
} from "../src/factory/model";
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

const NO_MATERIAL: MaterialListing = { state: "none", files: [], truncated: false };

export class FakeServer {
  board: Board = { worker: "running", serials: [] };
  inbox: InboxIdea[] = [];
  usage: Usage = usage();
  /** Open and answered; the list has the open ones. */
  decisions: Decision[] = [];
  designJobs: DesignJob[] = [];
  designs: Design[] = [];
  trends: Trends = { active: [], archived: [], unreadable: [] };
  research: ResearchStatus = research();
  drafts: Draft[] = [];
  readonly choices = new Map<number, VisionChoice>(); // by the decision
  readonly materials = new Map<number, MaterialListing>();
  text = "content";
  readonly sent: Sent[] = [];
  readonly #next = new Map<string, Answer[]>();

  /** Answers the next such request in another way. */
  next(request: `${"GET" | "POST"} /api/${string}`, answer: Answer): void {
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
    return Promise.resolve(method === "POST" ? this.#write(url, init) : this.#read(url));
  };

  #read(url: string): Response {
    if (url === "/api/board") return json(this.board);
    if (url === "/api/inbox") return json(this.inbox);
    if (url === "/api/usage") return json(this.usage);
    if (url === "/api/design-jobs") return json(this.designJobs);
    if (url === "/api/designs") return json(this.designs);
    if (url === "/api/trends") return json(this.trends);
    if (url === "/api/research") return json(this.research);
    if (url === "/api/publications/unconfirmed") return json(this.drafts);
    if (url === "/api/decisions") return json(this.decisions.filter((each) => !each.answer));
    const [, id, rest] = /^\/api\/decisions\/(\d+)(\/.*)?$/.exec(url) ?? [];
    if (rest === "/designs") return json(this.choices.get(Number(id)) ?? null);
    if (rest === "/material") return json(this.materials.get(Number(id)) ?? NO_MATERIAL);
    if (rest) return new Response(this.text);
    const found = this.decisions.find((each) => each.id === Number(id));
    return found ? json(found) : json({ detail: "not found" }, 404);
  }

  #startDesign(slug: string): Response {
    const job = designJob({ idea_slug: slug });
    this.designJobs = [job];
    this.inbox = this.inbox.map((each) =>
      each.slug === slug ? { ...each, design_job: job } : each,
    );
    return json(job, 202);
  }

  #requestAnalysis(): Response {
    this.research = research({
      unfinished: {
        status: "requested",
        origin: "owner",
        requested_at: "2030-01-01T10:00:00Z",
        waits_until: null,
      },
    });
    return json({ detail: "requested" }, 202);
  }

  #write(url: string, init: RequestInit | undefined): Response {
    if (url.startsWith("/api/designs")) return json({ id: "paper-cut" });
    if (url === "/api/inbox") return json({ slug: "a-p", status: "inbox" }, 201);
    if (url === "/api/trends/analysis") return this.#requestAnalysis();
    if (url.endsWith("/design")) return this.#startDesign(url.split("/")[3]!);
    const confirmed = /^\/api\/publications\/(\d+)\/confirm$/.exec(url);
    if (confirmed) {
      this.drafts = this.drafts.filter((each) => each.publication_id !== Number(confirmed[1]));
      return json({ publication_id: Number(confirmed[1]) });
    }
    const id = Number(/^\/api\/decisions\/(\d+)\/answer$/.exec(url)?.[1]);
    const sent = JSON.parse(String(init?.body)) as { answer: Decision["answer"] };
    const index = this.decisions.findIndex((each) => each.id === id);
    const answered = { ...this.decisions[index]!, ...sent, answered_via: "ui" as const };
    this.decisions[index] = answered;
    return json({ decision: answered, recorded: true });
  }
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

export const design = (changes: Partial<Design> = {}): Design => ({
  id: "paper-cut",
  name: "paper-cut",
  description: null,
  status: "ready",
  pictures: [],
  links: [],
  job: null,
  ...changes,
});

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
  origin: "owner",
  text: "A fox who keeps a lighthouse",
  created_at: "2030-01-01T10:00:00Z",
  current_step: null,
  activity: [],
  waiting: null,
  design_brief: false,
  design_job: null,
  design_needs_image: null,
  trends: [],
  ...changes,
});

export const designJob = (changes: Partial<DesignJob> = {}): DesignJob => ({
  id: 1,
  name: "paper-cut",
  idea_slug: "fox-p",
  design_id: null,
  status: "ready",
  step: "specification",
  round: 1,
  waiting_for: "production",
  waits_until: null,
  decision_id: null,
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

export const decision = (changes: Partial<Decision> = {}): Decision => ({
  id: 1,
  kind: "approval",
  subject: "fox-p: vision",
  reason: "The vision of 3 episodes is ready.",
  material: "serials/fox-p/vision.md",
  step_run_id: 1,
  serial_id: 1,
  episode_id: null,
  created_at: "2030-01-01T10:00:00Z",
  answer: null,
  instructions: null,
  answered_via: null,
  ...changes,
});

export const listing = (
  ...files: [path: string, contentType: string | null][]
): MaterialListing => ({
  state: "found",
  files: files.map(([path, content_type]) => ({ path, size: 7, content_type })),
  truncated: false,
});

export const source = (changes: Partial<SourceStatus> = {}): SourceStatus => ({
  name: "hacker-news",
  state: "ok",
  newest: "2030-01-01T10:00:00Z",
  next_due: "2030-01-02T10:00:00Z",
  missing_setting: null,
  failure: null,
  ...changes,
});

export const research = (
  analysis: Partial<ResearchStatus["analysis"]> = {},
  sources: SourceStatus[] = [],
): ResearchStatus => ({
  analysis: {
    unfinished: null,
    last: null,
    scheduled: true,
    next_due: "2030-01-04T10:00:00Z",
    worker: "running",
    ...analysis,
  },
  sources,
});

export const trend = (changes: Partial<Trend> = {}): Trend => ({
  id: "lamps-1",
  name: "Lamps",
  stage: "rising",
  last_seen: "2030-01-01",
  evidence: [{ seen: "2030-01-01", address: "https://example.com/a", text: "Three clips" }],
  ideas: [],
  ...changes,
});
