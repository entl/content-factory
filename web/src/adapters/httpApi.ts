/** The API over HTTP, on the page's own origin. */

import type {
  AnswerResult,
  Board,
  Decision,
  Design,
  DesignJob,
  DesignProposal,
  Draft,
  IdeaStatus,
  InboxIdea,
  MaterialListing,
  ResearchStatus,
  Trends,
  Verdict,
  VisionChoice,
} from "../factory/model";
import type {
  AddResult,
  AnalysisOutcome,
  AnswerOutcome,
  ChangeOutcome,
  ConfirmOutcome,
  DesignOutcome,
  FactoryApi,
  WriteFailure,
} from "../factory/ports";
import type { Usage } from "../factory/usage";

// What a header may carry: printable Latin-1.
const SENDABLE = /^[\x20-\x7e\xa0-\xff]+$/;

export class HttpApi implements FactoryApi {
  readonly #fetch: typeof fetch;

  constructor(fetcher: typeof fetch) {
    this.#fetch = fetcher;
  }

  board(): Promise<Board> {
    return this.#read<Board>("/api/board");
  }

  inbox(): Promise<InboxIdea[]> {
    return this.#read<InboxIdea[]>("/api/inbox");
  }

  usage(): Promise<Usage> {
    return this.#read<Usage>("/api/usage");
  }

  designs(): Promise<Design[]> {
    return this.#read<Design[]>("/api/designs");
  }

  designPictureUrl(designId: string, pictureId: number): string {
    return `/api/designs/${encodeURIComponent(designId)}/pictures/${pictureId}`;
  }

  proposeDesign(proposal: DesignProposal, secret: string): Promise<ChangeOutcome> {
    return this.#change("/api/designs", proposal, secret);
  }

  renameDesign(
    designId: string,
    name: string,
    description: string,
    secret: string,
  ): Promise<ChangeOutcome> {
    return this.#change(designPath(designId), { name, description }, secret);
  }

  addDesignPicture(designId: string, picture: Blob, secret: string): Promise<ChangeOutcome> {
    return this.#change(`${designPath(designId)}/pictures`, picture, secret);
  }

  replaceDesignPicture(
    designId: string,
    pictureId: number,
    picture: Blob,
    secret: string,
  ): Promise<ChangeOutcome> {
    return this.#change(`${designPath(designId)}/pictures/${pictureId}`, picture, secret);
  }

  archiveDesign(designId: string, secret: string): Promise<ChangeOutcome> {
    return this.#change(`${designPath(designId)}/archive`, null, secret);
  }

  restoreDesign(designId: string, secret: string): Promise<ChangeOutcome> {
    return this.#change(`${designPath(designId)}/restore`, null, secret);
  }

  buildDesign(designId: string, secret: string): Promise<ChangeOutcome> {
    return this.#change(`${designPath(designId)}/build`, null, secret);
  }

  trends(): Promise<Trends> {
    return this.#read<Trends>("/api/trends");
  }

  research(): Promise<ResearchStatus> {
    return this.#read<ResearchStatus>("/api/research");
  }

  async requestAnalysis(secret: string): Promise<AnalysisOutcome> {
    const response = await this.#post("/api/trends/analysis", null, secret);
    if ("kind" in response) return response;
    return response.ok ? { kind: "requested" } : failureOf(response);
  }

  designJobs(): Promise<DesignJob[]> {
    return this.#read<DesignJob[]>("/api/design-jobs");
  }

  async createDesign(slug: string, secret: string): Promise<DesignOutcome> {
    const path = `/api/inbox/${encodeURIComponent(slug)}/design`;
    const response = await this.#post(path, null, secret);
    if ("kind" in response) return response;
    return response.ok ? { kind: "started" } : failureOf(response);
  }

  decisions(): Promise<Decision[]> {
    return this.#read<Decision[]>("/api/decisions");
  }

  decision(id: number): Promise<Decision> {
    return this.#read<Decision>(`/api/decisions/${id}`);
  }

  decisionDesigns(decisionId: number): Promise<VisionChoice | null> {
    return this.#read<VisionChoice | null>(`/api/decisions/${decisionId}/designs`);
  }

  material(decisionId: number): Promise<MaterialListing> {
    return this.#read<MaterialListing>(`/api/decisions/${decisionId}/material`);
  }

  materialUrl(decisionId: number, path: string): string {
    const encoded = path.split("/").map(encodeURIComponent).join("/");
    return `/api/decisions/${decisionId}/material/${encoded}`;
  }

  async materialText(decisionId: number, path: string): Promise<string> {
    return (await this.#get(this.materialUrl(decisionId, path))).text();
  }

  unconfirmedDrafts(): Promise<Draft[]> {
    return this.#read<Draft[]>("/api/publications/unconfirmed");
  }

  async addIdea(text: string, secret: string): Promise<AddResult> {
    const response = await this.#post("/api/inbox", { text }, secret);
    return "kind" in response ? response : addResultOf(response);
  }

  async answer(
    decisionId: number,
    verdict: Verdict,
    instructions: string | null,
    secret: string,
    design: string | null = null,
  ): Promise<AnswerOutcome> {
    const body = {
      answer: verdict,
      ...(instructions === null ? {} : { instructions }),
      ...(design === null ? {} : { design }),
    };
    const response = await this.#post(`/api/decisions/${decisionId}/answer`, body, secret);
    if ("kind" in response) return response;
    if (!response.ok) return failureOf(response);
    const result = (await response.json().catch(() => null)) as AnswerResult | null;
    return result === null
      ? { kind: "failed", detail: "the answer of the server cannot be read" }
      : { kind: "answered", result };
  }

  async confirmDraft(publicationId: number, secret: string): Promise<ConfirmOutcome> {
    const path = `/api/publications/${publicationId}/confirm`;
    const response = await this.#post(path, null, secret);
    if ("kind" in response) return response;
    return response.ok ? { kind: "confirmed" } : failureOf(response);
  }

  async #change(path: string, body: unknown, secret: string): Promise<ChangeOutcome> {
    const response = await this.#post(path, body, secret);
    if ("kind" in response) return response;
    return response.ok ? { kind: "changed" } : failureOf(response);
  }

  /** The response, or why there is none to look at. A `Blob` is sent as it is. */
  async #post(path: string, body: unknown, secret: string): Promise<Response | WriteFailure> {
    // `fetch` would fail on it just as it does without a connection.
    if (!SENDABLE.test(secret)) return { kind: "unusable_secret" };
    const authorization = { Authorization: `Bearer ${secret}` };
    const file = body instanceof Blob;
    const type = file ? "application/octet-stream" : "application/json";
    let response: Response;
    try {
      response = await this.#fetch(path, {
        method: "POST",
        headers: body === null ? authorization : { "Content-Type": type, ...authorization },
        body: body === null ? null : file ? body : JSON.stringify(body),
      });
    } catch {
      return { kind: "unreachable" };
    }
    if (response.status === 401) return { kind: "wrong_secret" };
    if (response.status === 403) return { kind: "refused" };
    return response;
  }

  async #read<T>(path: string): Promise<T> {
    return (await (await this.#get(path)).json()) as T;
  }

  async #get(path: string): Promise<Response> {
    const response = await this.#fetch(path);
    if (!response.ok) throw new Error(`${path} answered ${response.status}`);
    return response;
  }
}

function designPath(designId: string): string {
  return `/api/designs/${encodeURIComponent(designId)}`;
}

interface ResponseBody {
  detail?: string;
  status?: IdeaStatus;
}

async function bodyOf(response: Response): Promise<ResponseBody> {
  return (await response.json().catch(() => ({}))) as ResponseBody;
}

async function failureOf(response: Response): Promise<WriteFailure> {
  const { detail } = await bodyOf(response);
  return { kind: "failed", detail: detail ?? `error ${response.status}` };
}

async function addResultOf(response: Response): Promise<AddResult> {
  if (response.status === 201) return { kind: "added" };
  if (response.status === 409) return { kind: "conflict" };
  const body = await bodyOf(response);
  if (response.status === 200 && body.status) return { kind: "known", status: body.status };
  const detail = body.detail ?? `error ${response.status}`;
  return { kind: response.status === 422 ? "invalid" : "failed", detail };
}
