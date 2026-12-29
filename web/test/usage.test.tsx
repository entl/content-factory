import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { agentRun, FakeServer, json, records, start, usage } from "./fakes";

const section = (name: string) => within(screen.getByRole("region", { name }));

const figure = (area: ReturnType<typeof section>, name: string) =>
  area.getByText(name, { selector: "dt" }).nextElementSibling;

async function shown(server = new FakeServer()) {
  const app = start("/usage", server);
  await screen.findByRole("heading", { name: "Claude" });
  return app;
}

describe("the usage page", () => {
  it("is in the navigation and shows the three sections", async () => {
    const server = new FakeServer();
    server.usage = usage({
      claude: {
        records: records([agentRun(), agentRun({ role: "animator", input_tokens: null })]),
        waits: [],
      },
      elevenlabs: { used: 120, limit: 1000, left: 880 },
    });
    await shown(server);

    expect(screen.getByRole("link", { name: "Usage" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText(/2030.*counted in UTC/)).toBeVisible();
    const claude = section("Claude");
    expect(claude.getByText("The pipeline is not waiting on the plan limit.")).toBeVisible();
    expect(figure(claude, "Runs")).toHaveTextContent("2");
    expect(figure(claude, "Time")).toHaveTextContent("2 min 30 s");
    const rows = claude.getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[2]!).getByText("animator")).toBeVisible();
    expect(within(rows[2]!).getByText("unknown")).toBeVisible();
    expect(within(rows[1]!).getByText("Succeeded")).toBeVisible();
    expect(figure(section("ElevenLabs"), "Left")).toHaveTextContent("880 credits");
    expect(figure(section("Disk"), "Free space")).toHaveTextContent("5 GB");
  });

  it("says what is left out of the list and the totals", async () => {
    const server = new FakeServer();
    const list = records([agentRun()]);
    const totals = { ...list.totals, runs: 240, runs_without_tokens: 3 };
    server.usage = usage({ claude: { records: { ...list, totals }, waits: [] } });
    await shown(server);

    expect(screen.getByText("Showing the newest 1 of 240 runs.")).toBeVisible();
    expect(screen.getByText(/not included in the token totals: 3/)).toBeVisible();
  });

  it.each([
    ["2999-01-01T00:00:00Z", /Vision: waits until/],
    ["2000-01-01T00:00:00Z", /Vision: the wait is over.*continues when the pipeline next runs/],
  ])("shows a wait until %s", async (until, text) => {
    const server = new FakeServer();
    server.usage = usage({
      claude: { records: records(), waits: [{ step: "vision", waits_until: until }] },
    });
    await shown(server);

    expect(section("Claude").getByRole("listitem")).toHaveTextContent(text);
  });

  it("shows loading, then a failed read", async () => {
    const server = new FakeServer();
    server.next("GET /api/usage", () => Promise.resolve(json({}, 503)));
    start("/usage", server);
    expect(screen.getByText("Loading…")).toBeVisible();

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("heading", { name: "Claude" })).toBeVisible();
  });

  it("has empty states and says when no limit is set", async () => {
    const server = new FakeServer();
    server.usage = usage({ elevenlabs: { used: 0, limit: null, left: null } });
    await shown(server);

    expect(screen.getByText("No agent runs this month.")).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText("Runs", { selector: "dt" })).toBeNull();
    expect(screen.getByText("No credits used this month.")).toBeVisible();
    expect(screen.getByText("No monthly limit is set.")).toBeVisible();
  });

  it("shows the limit when nothing is used", async () => {
    await shown();
    expect(figure(section("ElevenLabs"), "Monthly limit")).toHaveTextContent("credits");
  });

  it.each([
    [{ claude: { records: null, waits: [] } }, /record of agent runs cannot be read/],
    [{ elevenlabs: { used: null, limit: 10, left: null } }, /Nothing can be bought until/],
    [{ disk: null }, /disk space cannot be read/],
    [{ claude: { records: records([], { skipped_lines: 2 }), waits: [] } }, /cannot be used: 2/],
  ])("says what cannot be read and shows the rest", async (broken, message) => {
    const server = new FakeServer();
    server.usage = usage(broken);
    await shown(server);

    expect(screen.getByText(message)).toBeVisible();
    for (const name of ["Claude", "ElevenLabs", "Disk"]) {
      expect(screen.getByRole("heading", { name })).toBeVisible();
    }
    expect(screen.queryByText("No credits used this month.") === null).toBe("elevenlabs" in broken);
  });
});

describe("reading the usage again", () => {
  afterEach(() => vi.useRealTimers());

  const used = (credits: number) =>
    usage({ elevenlabs: { used: credits, limit: null, left: null } });

  it("follows a change, keeping the old figures until the new ones are there", async () => {
    const server = new FakeServer();
    server.usage = used(1);
    const { stream } = await shown(server);
    server.usage = used(2);

    stream().emit("changed");

    expect(screen.queryByText("Loading…")).toBeNull();
    expect(figure(section("ElevenLabs"), "Used")).toHaveTextContent("1 credits");
    expect(await screen.findByText("2 credits")).toBeVisible();
  });

  it("reads every minute, and no more after the page is left", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const server = new FakeServer();
    server.usage = used(1);
    await shown(server);
    server.usage = used(2);

    await act(() => vi.advanceTimersByTimeAsync(60_000));

    expect(screen.getByText("2 credits")).toBeVisible();
    expect(server.count("GET /api/usage")).toBe(2);
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(
      screen.getByRole("link", { name: "Board" }),
    );
    await act(() => vi.advanceTimersByTimeAsync(180_000));
    expect(server.count("GET /api/usage")).toBe(2);
  });
});
