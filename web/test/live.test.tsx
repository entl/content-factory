import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChangeFeed, RETRY_MS } from "../src/live/changeFeed";
import { LiveReading } from "../src/live/liveReading";
import { FakeServer, FakeStream, held, idea, serial, start } from "./fakes";

const withSerial = (slug: string) => ({ worker: "running" as const, serials: [serial({ slug })] });

describe("live updates", () => {
  it("updates the board on a change, with one stream for all pages", async () => {
    const server = new FakeServer();
    const { stream, streams } = start("/", server);
    await screen.findByText(/No serials yet/);
    server.board = withSerial("fox-p");

    stream().emit("changed");
    expect(await screen.findByRole("heading", { name: "fox-p" })).toBeVisible();

    await userEvent.click(screen.getByRole("link", { name: "Inbox" }));
    await screen.findByText(/The inbox is empty/);
    server.inbox = [idea({ text: "A new idea" })];
    stream().emit("changed");

    expect(await screen.findByText("A new idea")).toBeVisible();
    expect(streams).toHaveLength(1);
  });

  it("reads again after a change that came during a read", async () => {
    const server = new FakeServer();
    const first = held();
    server.next("GET /api/board", first.answer);
    const { stream } = start("/", server);
    server.board = withSerial("new-p");

    stream().emit("changed");
    stream().emit("changed");
    expect(server.count("GET /api/board")).toBe(1);
    await act(async () => first.release(withSerial("old-p")));

    expect(await screen.findByRole("heading", { name: "new-p" })).toBeVisible();
    expect(server.count("GET /api/board")).toBe(2);
  });

  it("ignores an older response that comes late", async () => {
    const older = held();
    const reads = [older.answer, async () => new Response('"newer"')];
    const reading = new LiveReading(async () => (await reads.shift()!()).json());

    reading.readNow();
    reading.readNow();
    await waitFor(() => expect(reading.state().data).toBe("newer"));
    older.release("older");
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(reading.state().data).toBe("newer");
  });
});

describe("a lost stream", () => {
  it("is announced, keeps the data, and is opened again when closed for good", async () => {
    const server = new FakeServer();
    server.board = withSerial("fox-p");
    const { stream, streams } = start("/", server);
    await screen.findByRole("heading", { name: "fox-p" });

    stream().emit("error", 2);

    expect(screen.getByText("Disconnected, reconnecting")).toBeVisible();
    expect(screen.getByRole("heading", { name: "fox-p" })).toBeVisible();
    await waitFor(() => expect(streams).toHaveLength(2));
    expect(streams[0]!.closed).toBe(true);
    const reads = server.count("GET /api/board");
    server.board = withSerial("owl-p");
    stream().emit("open");
    stream().emit("changed");

    expect(await screen.findByRole("heading", { name: "owl-p" })).toBeVisible();
    expect(screen.queryByText("Disconnected, reconnecting")).toBeNull();
    expect(screen.getByText("Connected again")).toBeInTheDocument();
    expect(server.count("GET /api/board")).toBe(reads + 1);
  });

  it("is left to the browser while it still tries", async () => {
    const { stream, streams } = start("/");
    stream().emit("error", 0);
    await new Promise((resolve) => setTimeout(resolve, 30));

    expect(screen.getByText("Disconnected, reconnecting")).toBeVisible();
    expect(streams).toHaveLength(1);
  });
});

describe("a page the browser keeps after it was left", () => {
  it("gives its stream back and opens one again when it is shown", async () => {
    const { streams, stream, server } = start("/");
    await screen.findByText(/No serials yet/);

    act(() => void window.dispatchEvent(new Event("pagehide")));
    expect(streams[0]!.closed).toBe(true);

    act(() => void window.dispatchEvent(new Event("pageshow")));
    expect(streams).toHaveLength(2);
    server.board = withSerial("fox-p");
    stream().emit("changed");
    expect(await screen.findByRole("heading", { name: "fox-p" })).toBeVisible();
  });
});

describe("reconnecting", () => {
  afterEach(() => vi.useRealTimers());

  it("waits a few seconds between attempts and ends when stopped", () => {
    vi.useFakeTimers();
    const streams: FakeStream[] = [];
    const feed = new ChangeFeed(() => {
      streams.push(new FakeStream());
      return streams.at(-1)!;
    });
    const stop = feed.start();

    streams[0]!.emit("error", 2);
    vi.advanceTimersByTime(RETRY_MS - 1);
    expect(streams).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(streams).toHaveLength(2);

    streams[1]!.emit("error", 2);
    stop();
    vi.advanceTimersByTime(RETRY_MS * 2);
    expect(streams).toHaveLength(2);
    expect(RETRY_MS).toBeGreaterThanOrEqual(2000);
  });
});
