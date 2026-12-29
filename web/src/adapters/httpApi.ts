/** The API over HTTP, on the page's own origin. */

import type { Board, IdeaStatus, InboxIdea } from "../factory/model";
import type { AddResult, FactoryApi } from "../factory/ports";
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

  async addIdea(text: string, secret: string): Promise<AddResult> {
    // `fetch` would fail on it just as it does without a connection.
    if (!SENDABLE.test(secret)) return { kind: "unusable_secret" };
    let response: Response;
    try {
      response = await this.#fetch("/api/inbox", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${secret}` },
        body: JSON.stringify({ text }),
      });
    } catch {
      return { kind: "unreachable" };
    }
    return resultOf(response);
  }

  async #read<T>(path: string): Promise<T> {
    const response = await this.#fetch(path);
    if (!response.ok) throw new Error(`${path} answered ${response.status}`);
    return (await response.json()) as T;
  }
}

async function resultOf(response: Response): Promise<AddResult> {
  if (response.status === 201) return { kind: "added" };
  if (response.status === 401) return { kind: "wrong_secret" };
  if (response.status === 403) return { kind: "refused" };
  if (response.status === 409) return { kind: "conflict" };
  const body = (await response.json().catch(() => ({}))) as {
    detail?: string;
    status?: IdeaStatus;
  };
  if (response.status === 200 && body.status) return { kind: "known", status: body.status };
  const detail = body.detail ?? `error ${response.status}`;
  return { kind: response.status === 422 ? "invalid" : "failed", detail };
}
