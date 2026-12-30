import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { episode, FakeServer, serial, start, stepRun } from "./fakes";

const until = "2030-01-02T03:04:00Z";

describe("the board", () => {
  it("shows serials with their episodes, running steps and waiting reasons", async () => {
    const server = new FakeServer();
    server.board = {
      worker: "running",
      serials: [
        serial({
          current_step: stepRun({ id: 2, step: "animation" }),
          activity: [stepRun({ step: "sfx" }), stepRun({ id: 2, step: "animation" })],
          waiting: { kind: "decision", decision_id: 4, subject: "Approve the vision <b>now</b>" },
          episodes: [
            episode({
              number: 1,
              status: "draft_sent",
              waiting: { kind: "step", waiting_reason: "the plan is used up", waits_until: until },
            }),
            episode({ number: 2, waiting: { kind: "paused" } }),
            episode({
              number: 3,
              waiting: { kind: "step", waiting_reason: null, waits_until: until },
            }),
            episode({
              number: 4,
              waiting: { kind: "step", waiting_reason: "no credits", waits_until: null },
            }),
          ],
        }),
        serial({ slug: "owl-p", status: "finished" }),
        serial({
          slug: "elk-p",
          status: "vision",
          waiting: { kind: "design", design: "paper-cut-night" },
        }),
      ],
    };
    start("/", server);

    const headings = await screen.findAllByRole("heading", { level: 2 });
    expect(headings.map((each) => each.textContent)).toEqual(["fox-p", "owl-p", "elk-p"]);
    expect(headings[2]!.closest("li")).toHaveTextContent(
      "WaitingFor the design paper-cut-night to be approved",
    );
    const fox = within(headings[0]!.closest("li")!);
    expect(fox.getByText("Sound effects, round 1: Running")).toBeVisible();
    expect(fox.getAllByText("Animation, round 1: Running")).toHaveLength(2);
    expect(fox.getByText(/Approve the vision <b>now<\/b>/)).toBeVisible();
    const time = new Date(until).toLocaleString();
    const card = (number: number) =>
      screen.getByRole("heading", { name: `Episode ${number}` }).closest("li")!;
    expect(card(1)).toHaveTextContent("Draft sent");
    expect(card(1)).toHaveTextContent(`the plan is used up, until ${time}`);
    expect(card(2)).toHaveTextContent("Paused");
    expect(card(3)).toHaveTextContent(`Waitinguntil ${time}`);
    expect(card(4)).toHaveTextContent("Waitingno credits");
    expect(screen.queryByText(/pipeline worker/)).toBeNull();
    expect(document.title).toBe("Board - content-factory");
  });

  it.each([
    ["stopped", "The pipeline worker has stopped. Start serve again to run steps."],
    ["not_connected", "serve runs with --api-only here, so no steps run."],
  ] as const)("says when the worker is %s", async (worker, message) => {
    const server = new FakeServer();
    server.board = { worker, serials: [] };
    start("/", server);

    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.getByRole("link", { name: "Add an idea in the Inbox." })).toBeVisible();
  });
});
