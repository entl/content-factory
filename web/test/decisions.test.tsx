import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { decision, FakeServer, held, json, listing, start } from "./fakes";

const SECRET = "s".repeat(32);
const DRAFT = { publication_id: 7, platform: "tiktok", serial_slug: "owl-p", episode_number: 2 };

const secretField = () => screen.queryByLabelText("Owner secret");
const comment = (subject = "fox-p: vision") =>
  screen.getByRole("textbox", { name: `Comment on ${subject}` });
const button = (label: string, subject = "fox-p: vision") =>
  screen.getByRole("button", { name: `${label}: ${subject}` });
const posts = (server: FakeServer) => server.sent.filter(({ method }) => method === "POST");

/** The Decisions page, with the secret already known to the tab. */
async function open(
  server: FakeServer,
  secret: string | null = SECRET,
  subject = "fox-p: vision",
) {
  if (secret !== null) sessionStorage.setItem("content-factory.owner-secret", secret);
  const app = start("/decisions", server);
  await screen.findByRole("heading", { level: 3, name: subject });
  return app;
}

function serverWith(...decisions: ReturnType<typeof decision>[]) {
  const server = new FakeServer();
  server.decisions = decisions.length > 0 ? decisions : [decision()];
  return server;
}

describe("the decisions page", () => {
  it("shows each decision with its material, text as written", async () => {
    const server = serverWith(
      decision(),
      decision({
        id: 2,
        kind: "escalation",
        subject: "owl-p: final review",
        reason: "The review did not pass.",
      }),
    );
    server.text = "# Title\n<script>alert(1)</script>";
    server.materials.set(1, listing(["vision.md", "text/plain; charset=utf-8"]));
    server.materials.set(
      2,
      listing(["a b.png", "image/png"], ["out/v.mp4", "video/mp4"], ["s.mp3", "audio/mpeg"]),
    );
    await open(server);

    const text = await screen.findByText(/<script>/);
    expect(text.textContent).toBe(server.text);
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByText(/^Approval, opened/)).toBeVisible();
    expect(screen.getByText(/^Escalation, opened/)).toBeVisible();
    expect(screen.getByText("The review did not pass.")).toBeVisible();

    const image = await screen.findByRole("img", { name: "a b.png" });
    expect(image).toHaveAttribute("src", "/api/decisions/2/material/a%20b.png");
    expect(image).toHaveAttribute("loading", "lazy");
    for (const [name, src] of [
      ["out/v.mp4", "/api/decisions/2/material/out/v.mp4"],
      ["s.mp3", "/api/decisions/2/material/s.mp3"],
    ]) {
      const player = screen.getByLabelText(name!);
      expect(player).toHaveAttribute("src", src);
      expect(player).toHaveAttribute("controls");
      expect(player).toHaveAttribute("preload", "metadata");
      expect(player).not.toHaveAttribute("autoplay");
    }
  });

  it("keeps the lines of a reason apart", async () => {
    await open(serverWith(decision({ reason: "Approve: go on.\nReject: end." })));
    expect(screen.getByText(/Approve: go on/)).toHaveClass("whitespace-pre-line");
  });

  it("says when nothing is open", async () => {
    start("/decisions");
    expect(await screen.findByText("Nothing is open.")).toBeVisible();
    expect(screen.getByText("No drafts wait to be confirmed.")).toBeVisible();
  });

  it.each([
    [{ state: "none", files: [], truncated: false }, "This decision has no material."],
    [{ state: "missing", files: [], truncated: false }, /The material is missing/],
    [{ state: "empty", files: [], truncated: false }, "The material is empty."],
    [listing(["page.html", null]), "This type of file cannot be shown."],
    [{ ...listing(["page.html", null]), truncated: true }, /Only some are shown/],
  ] as const)("explains %j and still takes an answer", async (material, message) => {
    const server = serverWith();
    server.materials.set(1, { ...material, files: [...material.files] });
    await open(server);

    expect(await screen.findByText(message)).toBeVisible();
    await userEvent.click(button("Approve"));
    expect(await screen.findByText("Decided: Approved in the web UI.")).toBeVisible();
  });

  it.each(["material", "material/v.md", "material/v.mp4"])(
    "says that %s failed to load and still takes an answer",
    async (failing) => {
      const server = serverWith();
      const file = failing.endsWith(".mp4") ? "video/mp4" : "text/plain";
      server.materials.set(1, listing([failing.replace("material/", ""), file]));
      if (!failing.endsWith(".mp4")) {
        server.next(`GET /api/decisions/1/${failing}`, () => Promise.resolve(json({}, 500)));
      }
      await open(server);

      if (failing.endsWith(".mp4")) fireEvent.error(await screen.findByLabelText("v.mp4"));

      expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load/);
      await userEvent.click(button("Approve"));
      expect(await screen.findByText("Decided: Approved in the web UI.")).toBeVisible();
    },
  );

  it.each([
    ["Approve", { answer: "approve" }],
    ["Reject", { answer: "reject" }],
    ["Request changes", { answer: "request_changes", instructions: "older fox" }],
  ])("sends %s with the comment only when it goes with it", async (label, body) => {
    const server = serverWith();
    await open(server);

    await userEvent.type(comment(), " older fox ");
    await userEvent.click(button(label));

    await screen.findByText(/^Decided:/);
    expect(posts(server).map((post) => JSON.parse(post.body!))).toEqual([body]);
    expect(posts(server)[0]!.headers["Authorization"]).toBe(`Bearer ${SECRET}`);
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });

  it("sends nothing for changes without a comment", async () => {
    const server = serverWith();
    await open(server);

    await userEvent.type(comment(), "   ");
    await userEvent.click(button("Request changes"));

    expect(screen.getByRole("alert")).toHaveTextContent("Say what to change.");
    expect(comment()).toHaveAttribute("aria-invalid", "true");
    expect(comment()).toHaveAccessibleDescription(/Say what to change/);
    expect(posts(server)).toHaveLength(0);
  });

  it.each([
    [{ serial_id: 1, episode_id: 2 }, /drops this episode and the later ones/],
    [{ serial_id: 1, episode_id: null }, /drops the whole serial/],
    [{ serial_id: null, episode_id: null }, /drops the idea/],
    // The question after a serial's design was not made: no step asked it.
    [{ serial_id: 1, step_run_id: null, subject: "fox-p: design" }, /drops the whole serial/],
    [
      { serial_id: null, step_run_id: null, subject: "Trend analysis" },
      /next scheduled analysis/,
    ],
    [{ serial_id: null, step_run_id: null, subject: "Design moss: text" }, /ends the design job/],
  ])("says what Reject drops for %j", async (ids, text) => {
    const asked = decision(ids);
    await open(serverWith(asked), SECRET, asked.subject);
    expect(button("Reject", asked.subject)).toHaveAccessibleDescription(text);
  });

  it("answers once while sending, and says why sending failed", async () => {
    const server = serverWith();
    const answer = held();
    server.next("POST /api/decisions/1/answer", answer.answer);
    await open(server);

    await userEvent.type(comment(), "older");
    await userEvent.click(button("Request changes"));
    await userEvent.click(button("Approve"));

    expect(posts(server)).toHaveLength(1);
    expect(button("Approve")).toHaveAttribute("aria-disabled", "true");
    await act(async () => answer.release({ detail: "the database cannot be used" }, 503));
    expect(screen.getByText(/could not be sent: the database cannot be used/)).toBeVisible();
    expect(comment()).toHaveValue("older");
    expect(button("Approve")).toHaveAttribute("aria-disabled", "false");
  });

  it("keeps a decision answered elsewhere as decided, and other comments", async () => {
    const server = serverWith(decision(), decision({ id: 2, subject: "owl-p: script" }));
    const { stream } = await open(server);
    await userEvent.type(comment("owl-p: script"), "half typed");

    server.decisions[0] = decision({
      answer: "request_changes",
      instructions: "more foxes",
      answered_via: "telegram",
    });
    stream().emit("changed");

    expect(await screen.findByText("Decided: Changes requested in Telegram.")).toBeVisible();
    expect(screen.getByText("Comment: more foxes")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Approve: fox-p: vision" })).toBeNull();
    expect(comment("owl-p: script")).toHaveValue("half typed");
    expect(comment("owl-p: script")).toHaveFocus();
  });

  it("shows the earlier answer when its own came second", async () => {
    const server = serverWith();
    const first = decision({ answer: "reject", answered_via: "telegram" });
    server.next("POST /api/decisions/1/answer", () =>
      Promise.resolve(json({ decision: first, recorded: false })),
    );
    await open(server);

    await userEvent.click(button("Approve"));

    const outcome = await screen.findByText("Decided: Rejected in Telegram.");
    const region = outcome.closest<HTMLElement>("[role=status]")!;
    expect(within(region).getByText(/decided before your answer arrived/)).toBeVisible();
    expect(region).toHaveFocus();
  });
});

describe("the drafts to confirm", () => {
  const confirm = () =>
    screen.getByRole("button", { name: "Confirm published: owl-p episode 2 on tiktok" });

  it("are confirmed and leave the list", async () => {
    const server = serverWith();
    server.drafts = [DRAFT];
    await open(server);

    await userEvent.click(confirm());

    expect(
      await screen.findByText("Confirmed as published: owl-p episode 2 on tiktok."),
    ).toBeVisible();
    expect(await screen.findByText("No drafts wait to be confirmed.")).toBeVisible();
    expect(server.count("POST /api/publications/7/confirm")).toBe(1);
  });

  it("leave the list when confirmed elsewhere", async () => {
    const server = serverWith();
    server.drafts = [DRAFT];
    const { stream } = await open(server);
    await screen.findByText("owl-p episode 2 on tiktok");

    server.drafts = [];
    stream().emit("changed");

    expect(await screen.findByText("No drafts wait to be confirmed.")).toBeVisible();
  });
});

describe("the owner secret on the decisions page", () => {
  it("is asked for once, for every answer", async () => {
    const server = serverWith(decision(), decision({ id: 2, subject: "owl-p: script" }));
    await open(server, null);

    await userEvent.click(button("Approve"));
    expect(screen.getByText("Enter the owner secret first.")).toBeVisible();
    expect(secretField()).toHaveFocus();
    await userEvent.type(secretField()!, SECRET);
    await userEvent.click(button("Approve"));
    await screen.findByText(/^Decided:/);
    await userEvent.click(button("Approve", "owl-p: script"));

    expect(posts(server)).toHaveLength(2);
    expect(secretField()).toBeNull();
  });

  it.each(["answer", "confirm"])("is asked again after a 401 on %s", async (write) => {
    const server = serverWith();
    server.drafts = [DRAFT];
    const path = write === "answer" ? "decisions/1/answer" : "publications/7/confirm";
    server.next(`POST /api/${path}`, () => Promise.resolve(json({ detail: "x" }, 401)));
    await open(server);
    await userEvent.type(comment(), "older");

    await userEvent.click(
      write === "answer"
        ? button("Approve")
        : screen.getByRole("button", { name: /^Confirm published/ }),
    );

    expect(await screen.findByText(/Wrong owner secret/)).toBeVisible();
    expect(secretField()).toHaveValue("");
    expect(sessionStorage.length).toBe(0);
    expect(comment()).toHaveValue("older");
  });
});

describe("the count of open decisions", () => {
  const link = () => screen.getByRole("link", { name: /^Decisions/ });

  it.each(["/", "/inbox", "/decisions", "/nonsense"])("is beside the link on %s", async (path) => {
    const server = serverWith(decision(), decision({ id: 2 }));
    server.drafts = [DRAFT];
    const { stream } = start(path, server);

    expect(await screen.findByText(", 2 open decisions")).toBeInTheDocument();

    server.decisions = [decision()];
    stream().emit("changed");
    expect(await screen.findByText(", 1 open decision")).toBeInTheDocument();
    expect(link()).toHaveTextContent("Decisions (1)");
  });

  it("is absent when it cannot be read", async () => {
    const server = serverWith();
    const { stream } = start("/", server);
    await screen.findByText(", 1 open decision");
    server.next("GET /api/decisions", () => Promise.resolve(json({}, 503)));

    stream().emit("changed");
    await screen.findByText(/No serials yet/);

    await expect.poll(() => link().textContent).toBe("Decisions");
  });
});

describe("the design of a vision", () => {
  const option = (id: string, name: string, built = true, available = true) => ({
    id,
    name,
    built,
    available,
  });

  async function choosing() {
    const server = serverWith();
    server.choices.set(1, {
      selected: "v6",
      suggested: "ink",
      options: [
        option("v6", "Lamp"),
        option("ink", "Ink", false),
        option("bare", "Bare", false, false),
      ],
    });
    await open(server);
    const field = await screen.findByRole("combobox", { name: "Design of fox-p: vision" });
    return { server, field };
  }

  it("selects the vision's design and marks what the others are", async () => {
    const { server, field } = await choosing();

    expect(field).toHaveValue("v6");
    expect(
      screen.getByRole("option", { name: "Ink (not built, Researcher's suggestion)" }),
    ).toBeEnabled();
    expect(screen.getByRole("option", { name: "Bare (not built, no picture)" })).toBeDisabled();
    await userEvent.click(button("Approve"));

    expect(JSON.parse(posts(server)[0]!.body!)).toEqual({ answer: "approve" });
  });

  it("sends another design with the approval, and says the vision is rewritten", async () => {
    const { server, field } = await choosing();

    await userEvent.selectOptions(field, "ink");
    await userEvent.click(button("Rewrite vision for this design"));

    expect(JSON.parse(posts(server)[0]!.body!)).toEqual({ answer: "approve", design: "ink" });
  });
});
