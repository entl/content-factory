import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  decision,
  designJob,
  FakeServer,
  held,
  idea,
  json,
  listing,
  research,
  source,
  start,
  trend,
} from "./fakes";

const SECRET = "s".repeat(32);
const at = (value: string) => new Date(value).toLocaleString();
const runButton = () => screen.getByRole("button", { name: /Run analysis now|Asking/ });
const section = (name: string) => within(screen.getByRole("region", { name }));

describe("the trends", () => {
  it("shows active and archived ones apart, and names unreadable files", async () => {
    const server = new FakeServer();
    server.trends = {
      active: [trend()],
      archived: [trend({ id: "maps-2", name: "Old maps", stage: "fading" })],
      unreadable: [{ name: "broken.md", archived: true, reason: "it is blank" }],
    };
    start("/memory", server);
    expect(screen.getAllByText("Loading…")).not.toHaveLength(0);

    expect(await screen.findByText("broken.md (archive): it is blank")).toBeVisible();
    const active = section("Active trends");
    expect(active.getByRole("heading", { name: "Lamps" })).toBeVisible();
    expect(active.getByText(/Stage: Rising. Last seen/)).toHaveTextContent("2030-01-01");
    expect(active.getByRole("list", { name: "Evidence: Lamps" })).toHaveTextContent("Three clips");
    expect(active.queryByRole("heading", { name: "Old maps" })).toBeNull();
    expect(section("Archived trends").getByText(/Stage: Fading/)).toBeVisible();
  });

  it("says when there are none, and fails apart from the research status", async () => {
    const server = new FakeServer();
    server.next("GET /api/trends", () => Promise.resolve(json({ detail: "x" }, 503)));
    start("/memory", server);

    await userEvent.click(await screen.findByRole("button", { name: "Try again: trends" }));

    expect(await screen.findByText("No active trends yet.")).toBeVisible();
    expect(screen.getByText("No archived trends.")).toBeVisible();
    expect(screen.getByText("No analysis has ended yet.")).toBeVisible();
  });

  it("links only web addresses and shows HTML as text", async () => {
    const server = new FakeServer();
    server.trends.active = [
      trend({
        name: "<b>Lamps</b>",
        evidence: [
          { seen: "2030-01-01", address: "https://example.com/a?b", text: "<i>clips</i>" },
          { seen: "2030-01-01", address: "javascript:alert(1)", text: "other" },
        ],
      }),
    ];
    start("/memory", server);

    const link = await screen.findByRole("link", { name: "example.com" });
    expect(link).toHaveAttribute("href", "https://example.com/a?b");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("javascript:alert(1)").closest("a")).toBeNull();
    expect(screen.getByRole("heading", { name: "<b>Lamps</b>" })).toBeVisible();
    expect(screen.getByText(/<i>clips<\/i>/)).toBeVisible();
  });

  it("leads to an idea in the inbox and back", async () => {
    const server = new FakeServer();
    server.trends.active = [
      trend({
        ideas: [
          { slug: "tide-r", status: "inbox", serial_slug: null },
          { slug: "moss-r", status: "started", serial_slug: "moss" },
          { slug: "gone-r", status: "dropped", serial_slug: null },
        ],
      }),
    ];
    server.inbox = [
      idea({
        slug: "tide-r",
        origin: "researcher",
        trends: [
          { id: "lamps-1", name: "Lamps", state: "active" },
          { id: "maps-2", name: "Old maps", state: "archived" },
          { id: "kites-3", name: "Kites", state: "not_found" },
        ],
      }),
    ];
    start("/memory#trend-lamps-1", server);
    const heading = await screen.findByRole("heading", { name: "Lamps" });
    expect(heading.closest("li")).toHaveFocus();
    const ideas = screen.getByRole("list", { name: "Ideas: Lamps" });
    expect(ideas).toHaveTextContent("started as serial moss. See the board.");
    expect(ideas).toHaveTextContent("Idea gone-r: dropped.");
    expect(within(ideas).queryByRole("link", { name: "gone-r" })).toBeNull();

    await userEvent.click(within(ideas).getByRole("link", { name: "tide-r" }));

    const text = await screen.findByText("A fox who keeps a lighthouse");
    expect(text.closest("li")).toHaveFocus();
    expect(screen.getByRole("link", { name: "Old maps" }).parentElement).toHaveTextContent(
      "Trends: Lamps, Old maps (archived), Kites",
    );
    expect(screen.queryByRole("link", { name: "Kites" })).toBeNull();

    await userEvent.click(screen.getByRole("link", { name: "Lamps" }));
    const back = await screen.findByRole("heading", { name: "Lamps" });
    expect(back.closest("li")).toHaveFocus();
  });
});

describe("running an analysis", () => {
  async function press() {
    await userEvent.type(screen.getByLabelText("Owner secret"), SECRET);
    await userEvent.click(runButton());
  }

  it("sends once with the secret, then shows how it ends without a reload", async () => {
    const server = new FakeServer();
    const { stream } = start("/memory", server);
    expect(await screen.findByText("An analysis uses the Claude plan.")).toBeVisible();

    await press();

    expect(await screen.findByText(/Waiting to start/)).toBeVisible();
    expect(runButton()).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(runButton());
    const posts = server.sent.filter(({ method }) => method === "POST");
    expect(posts.map(({ url }) => url)).toEqual(["/api/trends/analysis"]);
    expect(posts[0]!.headers["Authorization"]).toBe(`Bearer ${SECRET}`);

    server.research = research({
      last: {
        status: "failed",
        ended_at: "2030-01-01T11:00:00Z",
        failure_reason: "the researcher did not finish",
        decision_id: 4,
        decision_open: true,
      },
    });
    stream().emit("changed");

    expect(await screen.findByText(/Reason: the researcher did not finish\./)).toBeVisible();
    expect(screen.getByRole("link", { name: "open the decision" })).toHaveAttribute(
      "href",
      "/decisions#decision-4",
    );
    expect(runButton()).toHaveAttribute("aria-disabled", "false");
  });

  it.each([
    ["running", null, "Running."],
    ["waiting", "2030-01-01T12:00:00Z", `until ${at("2030-01-01T12:00:00Z")}.`],
  ] as const)("is disabled while one is %s", async (status, waits_until, text) => {
    const server = new FakeServer();
    server.research = research({
      unfinished: { status, origin: "schedule", requested_at: "2030-01-01T10:00:00Z", waits_until },
    });
    const { stream } = start("/memory", server);

    expect(await screen.findByText(/asked for by the schedule/)).toHaveTextContent(text);
    expect(runButton()).toHaveAttribute("aria-disabled", "true");

    server.research = research({
      last: {
        status: "succeeded",
        ended_at: "2030-01-01T11:00:00Z",
        failure_reason: null,
        decision_id: null,
        decision_open: false,
      },
    });
    stream().emit("changed");
    expect(await screen.findByText(/Last analysis: done/)).toBeVisible();
    expect(runButton()).toHaveAttribute("aria-disabled", "false");
  });

  it("shows a refusal and reads the status again", async () => {
    const server = new FakeServer();
    const answer = held();
    server.next("POST /api/trends/analysis", answer.answer);
    start("/memory", server);
    await screen.findByText("An analysis uses the Claude plan.");

    await press();
    expect(runButton()).toHaveAttribute("aria-disabled", "true");
    answer.release({ detail: "an analysis is already running" }, 409);

    expect(await screen.findByText(/not requested: an analysis is already running/)).toBeVisible();
    expect(server.count("GET /api/research")).toBe(2);
  });

  it("asks for the secret again after a wrong one", async () => {
    const server = new FakeServer();
    server.next("POST /api/trends/analysis", () => Promise.resolve(json({ detail: "x" }, 401)));
    start("/memory", server);
    await screen.findByText("An analysis uses the Claude plan.");

    await press();

    expect(await screen.findByText(/Wrong owner secret/)).toBeVisible();
    expect(screen.getByLabelText("Owner secret")).toHaveValue("");
  });
});

describe("what is not known is not shown as healthy", () => {
  it.each([
    [{ state: "off", missing_setting: "YOUTUBE_API_KEY", next_due: null }, "Off: YOUTUBE_API_KEY is not set."],
    [{ state: "failing", failure: "no answer" }, "Failing: no answer. It is tried again at"],
    [{ state: "not_checked", next_due: null }, "Not checked yet. Due now."],
    [{ state: "not_running", next_due: null }, "Not running: this process collects nothing."],
  ] as const)("shows a source as %j", async (changes, text) => {
    const server = new FakeServer();
    server.research = research({}, [source(changes)]);
    start("/memory", server);

    const name = await screen.findByText("hacker-news");
    expect(name.parentElement).toHaveTextContent(text);
    expect(name.parentElement).not.toHaveTextContent("OK");
  });

  it("says that the schedule is off and that no worker runs", async () => {
    const server = new FakeServer();
    server.research = research({
      scheduled: false,
      next_due: null,
      worker: "stopped",
      unfinished: {
        status: "running",
        origin: "owner",
        requested_at: "2030-01-01T10:00:00Z",
        waits_until: null,
      },
      last: {
        status: "failed",
        ended_at: "2030-01-01T09:00:00Z",
        failure_reason: null,
        decision_id: null,
        decision_open: false,
      },
    });
    start("/memory", server);

    expect(await screen.findByText(/The schedule is off/)).toBeVisible();
    expect(screen.getByText(/starts once the factory runs/)).toBeVisible();
    expect(screen.getByText(/asked for by you/)).not.toHaveTextContent("Running");
    expect(screen.getByText(/The reason was not recorded/)).toBeVisible();
  });
});

describe("finished designs", () => {
  it("lists an approved one whose idea has left the inbox", async () => {
    const server = new FakeServer();
    server.designJobs = [designJob({ status: "approved", waiting_for: null })];
    start("/inbox", server);

    expect(await screen.findByText("Design approved: paper-cut")).toBeVisible();
  });

  it("leads to a design's decision, with its stills, to approve it", async () => {
    const server = new FakeServer();
    server.decisions = [decision({ id: 7, subject: "Design sea", step_run_id: null })];
    server.materials.set(7, listing(["still-1.png", "image/png"]));
    server.designJobs = [
      designJob({ status: "asking", waiting_for: "owner", decision_id: 7 }),
    ];
    start("/inbox", server);

    await userEvent.click(await screen.findByRole("link", { name: "open the decision" }));
    expect(await screen.findByRole("img")).toHaveAttribute(
      "src",
      "/api/decisions/7/material/still-1.png",
    );
    await userEvent.type(screen.getByLabelText("Owner secret"), SECRET);
    await userEvent.click(screen.getByRole("button", { name: /Approve/ }));

    expect(await screen.findByText(/Decided: Approved/)).toBeVisible();
  });
});
