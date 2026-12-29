// @vitest-environment node
import { EventEmitter } from "node:events";
import type { IncomingMessage, ServerResponse } from "node:http";
import { describe, expect, it, vi } from "vitest";
import { endTogether, isOwnRequest, refuseForeign } from "./devServer";

const PORT = 5200;

describe("the dev server's request check", () => {
  it.each([
    { host: ["127.0.0.1:5200"] },
    { host: ["localhost:5200"], origin: ["http://localhost:5200"] },
    { host: ["127.0.0.1:5200"], "sec-fetch-site": ["same-origin"] },
    { host: ["127.0.0.1:5200"], "sec-fetch-site": ["none"] },
  ])("lets the own origin through: %j", (headers) => {
    expect(isOwnRequest(headers, PORT)).toBe(true);
  });

  it.each([
    {},
    { host: ["evil.example:5200"] },
    { host: ["127.0.0.1:5201"] },
    { host: ["127.0.0.1:5200", "evil.example"] },
    { host: ["127.0.0.1:5200"], origin: ["http://evil.example"] },
    { host: ["127.0.0.1:5200"], origin: ["null"] },
    { host: ["127.0.0.1:5200"], "sec-fetch-site": ["cross-site"] },
    { host: ["127.0.0.1:5200"], "sec-fetch-site": ["same-site"] },
  ])("refuses the rest: %j", (headers) => {
    expect(isOwnRequest(headers, PORT)).toBe(false);
  });

  it("answers 403 and passes nothing on", () => {
    const next = vi.fn();
    const response = { statusCode: 200, setHeader: vi.fn(), end: vi.fn() };
    const request = {
      socket: { localPort: PORT },
      headersDistinct: { host: ["evil.example"] },
    };

    refuseForeign(
      request as unknown as IncomingMessage,
      response as unknown as ServerResponse,
      next,
    );

    expect(response.statusCode).toBe(403);
    expect(next).not.toHaveBeenCalled();
  });
});

describe("an answer passed on by the dev server", () => {
  function passedOn(state: { complete: boolean; writableFinished: boolean }) {
    const answer = Object.assign(new EventEmitter(), {
      complete: state.complete,
      destroy: vi.fn(),
    });
    const response = Object.assign(new EventEmitter(), {
      writableFinished: state.writableFinished,
      destroy: vi.fn(),
    });
    endTogether(
      answer as unknown as IncomingMessage,
      response as unknown as ServerResponse,
    );
    return { answer, response };
  }

  it("is dropped for the browser when the API breaks off", () => {
    const { answer, response } = passedOn({ complete: false, writableFinished: false });
    answer.emit("close");
    expect(response.destroy).toHaveBeenCalled();
  });

  it("is dropped at the API when the browser leaves", () => {
    const { answer, response } = passedOn({ complete: false, writableFinished: false });
    response.emit("close");
    expect(answer.destroy).toHaveBeenCalled();
  });

  it("is left alone when it was passed on whole", () => {
    const { answer, response } = passedOn({ complete: true, writableFinished: true });
    answer.emit("close");
    response.emit("close");
    expect(answer.destroy).not.toHaveBeenCalled();
    expect(response.destroy).not.toHaveBeenCalled();
  });
});
