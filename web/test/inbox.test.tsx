import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { decision, designJob, FakeServer, held, idea, json, start, stepRun } from "./fakes";

const SECRET = "s".repeat(32);

const textField = () => screen.getByRole("textbox", { name: "New idea" });
const secretField = () => screen.queryByLabelText("Owner secret");
const addButton = () => screen.getByRole("button", { name: /Add idea|Adding/ });

async function add(text = "A fox", secret: string | null = SECRET) {
  await userEvent.type(textField(), text);
  if (secret !== null) await userEvent.type(secretField()!, secret);
  await userEvent.click(addButton());
}

const posts = (server: FakeServer) => server.sent.filter(({ method }) => method === "POST");

describe("the inbox", () => {
  it("shows each idea with its line breaks, time and progress", async () => {
    const server = new FakeServer();
    server.inbox = [
      idea({
        text: "one\n<i>two</i>",
        current_step: stepRun({ step: "safety_check", status: "waiting" }),
        waiting: { kind: "step", waiting_reason: "the plan is used up", waits_until: null },
      }),
      idea({ slug: "lost-p", text: null }),
    ];
    start("/inbox", server);

    const text = await screen.findByText(/<i>two<\/i>/);
    expect(text.textContent).toBe("one\n<i>two</i>");
    expect(screen.getByText("Safety check, round 1: Waiting")).toBeVisible();
    expect(screen.getByText("the plan is used up")).toBeVisible();
    expect(screen.getByRole("heading", { name: "lost-p" })).toBeVisible();
    expect(screen.getByText("The text of this idea is missing.")).toBeVisible();
    expect(screen.getAllByText(new Date("2030-01-01T10:00:00Z").toLocaleString())).toHaveLength(2);
  });

  it("marks the researcher's ideas and shows an address as plain text", async () => {
    const server = new FakeServer();
    const reference = "Reference: https://example.com/a (the light)";
    server.inbox = [
      idea({ text: "Mine" }),
      idea({ slug: "tide-r", origin: "researcher", text: reference }),
    ];
    start("/inbox", server);

    const text = await screen.findByText(reference);
    const [mine, theirs] = screen.getAllByRole("listitem").filter((item) => item.querySelector("p"));
    expect(theirs).toHaveTextContent("From the researcher");
    expect(mine).not.toHaveTextContent("From the researcher");
    expect(text.querySelector("a")).toBeNull();
  });

  it.each([
    [201, { slug: "a-p", status: "inbox" }, "Idea added."],
    [200, { slug: "a-p", status: "inbox" }, "This idea is already in the inbox."],
    [200, { slug: "a-p", status: "started" }, "This idea was already started."],
    [200, { slug: "a-p", status: "dropped" }, "This idea was dropped earlier."],
  ])("clears the field and reads at once after %s %j", async (status, body, message) => {
    const server = new FakeServer();
    server.next("POST /api/inbox", () => Promise.resolve(json(body, status)));
    start("/inbox", server);
    await screen.findByText(/The inbox is empty/);

    await add();

    expect(await screen.findByText(message)).toHaveAttribute("role", "status");
    expect(textField()).toHaveValue("");
    expect(server.count("GET /api/inbox")).toBe(2);
  });

  it.each([
    [409, { detail: "x" }, /Conflict/],
    [422, { detail: "the idea is blank" }, /cannot be taken: the idea is blank/],
    [401, { detail: "x" }, /Wrong owner secret/],
    [403, { detail: "refused" }, /API_OWNER_SECRET may not be set on the server/],
    [503, { detail: "the database cannot be used" }, /the database cannot be used/],
  ])("keeps the text after %s", async (status, body, message) => {
    const server = new FakeServer();
    server.next("POST /api/inbox", () => Promise.resolve(json(body, status)));
    start("/inbox", server);

    await add();

    expect(await screen.findByText(message)).toBeVisible();
    expect(textField()).toHaveValue("A fox");
  });

  it("keeps the text when the server cannot be reached", async () => {
    const server = new FakeServer();
    server.next("POST /api/inbox", () => Promise.reject(new TypeError("failed to fetch")));
    start("/inbox", server);

    await add();

    expect(await screen.findByText("The server is not reachable.")).toBeVisible();
    expect(textField()).toHaveValue("A fox");
  });

  it("sends once while sending, and a live update changes neither text nor focus", async () => {
    const server = new FakeServer();
    const answer = held();
    server.next("POST /api/inbox", answer.answer);
    const { stream } = start("/inbox", server);

    await add();
    await userEvent.click(addButton());
    await userEvent.type(textField(), "{Enter}more");
    server.inbox = [idea()];
    stream().emit("changed");
    await screen.findByText("A fox who keeps a lighthouse");

    expect(posts(server)).toHaveLength(1);
    expect(addButton()).toHaveAttribute("aria-disabled", "true");
    expect(textField()).toHaveValue("A fox");
    expect(textField()).toHaveFocus();
    await act(async () => answer.release({ slug: "a-p", status: "inbox" }, 201));
    expect(textField()).toHaveValue("");
  });
});

describe("the owner secret", () => {
  it("is asked for, kept for the tab only and sent only as a header", async () => {
    const server = new FakeServer();
    start("/inbox", server);

    await add();
    await screen.findByText("Idea added.");

    const [post] = posts(server);
    expect(post!.headers["Authorization"]).toBe(`Bearer ${SECRET}`);
    expect(post!.url).toBe("/api/inbox");
    expect(post!.body).toBe(JSON.stringify({ text: "A fox" }));
    expect(server.sent.filter(({ method }) => method === "GET").map(({ headers }) => headers))
      .toEqual(expect.arrayContaining([{}]));
    expect(server.sent.filter(({ headers }) => "Authorization" in headers)).toHaveLength(1);
    expect(Object.values(sessionStorage)).toEqual([SECRET]);
    expect(localStorage.length).toBe(0);
    expect(secretField()).toBeNull();
  });

  it("is forgotten and asked for again after a 401", async () => {
    const server = new FakeServer();
    server.next("POST /api/inbox", () => Promise.resolve(json({ detail: "x" }, 401)));
    start("/inbox", server);

    await add();
    await screen.findByText(/Wrong owner secret/);

    expect(secretField()).toHaveValue("");
    expect(sessionStorage.length).toBe(0);
  });

  it("can be replaced, as after a 403", async () => {
    const server = new FakeServer();
    server.next("POST /api/inbox", () => Promise.resolve(json({ detail: "refused" }, 403)));
    start("/inbox", server);
    await add();
    await screen.findByText(/refused/);
    expect(secretField()).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Replace secret" }));
    await userEvent.type(secretField()!, "another");
    await userEvent.click(addButton());
    await screen.findByText("Idea added.");

    expect(posts(server)[1]!.headers["Authorization"]).toBe("Bearer another");
    expect(Object.values(sessionStorage)).toEqual(["another"]);
  });

  it("that no header can carry is invalid, not a connection error", async () => {
    const server = new FakeServer();
    start("/inbox", server);

    await add("A fox", "пароль");

    expect(await screen.findByText(/Invalid owner secret/)).toBeVisible();
    expect(posts(server)).toHaveLength(0);
    expect(secretField()).toBeVisible();
    expect(textField()).toHaveValue("A fox");
  });

  it("is asked for again when only blanks were typed", async () => {
    const server = new FakeServer();
    start("/inbox", server);

    await add("A fox", "   ");

    expect(screen.getByText("Enter the owner secret first.")).toHaveAttribute("role", "status");
    expect(secretField()).toHaveFocus();
    expect(posts(server)).toHaveLength(0);
  });

  it("leaves the focus on a field when its own field goes away", async () => {
    start("/inbox");
    await userEvent.type(textField(), "A fox");

    await userEvent.type(secretField()!, `${SECRET}{Enter}`);
    await screen.findByText("Idea added.");

    expect(textField()).toHaveFocus();
  });
});

describe("design jobs", () => {
  const create = () => screen.queryByRole("button", { name: /Create design/ });

  it.each([
    ["no usable brief", { design_brief: false }, false],
    ["a brief", { design_brief: true }, true],
    ["a rejected job", { design_brief: true, design_job: designJob({ status: "rejected" }) }, true],
    ["an unfinished job", { design_brief: true, design_job: designJob() }, false],
    ["an approved job", { design_brief: true, design_job: designJob({ status: "approved" }) }, false],
  ])("offers a design for an idea with %s", async (_, changes, offered) => {
    const server = new FakeServer();
    server.inbox = [idea(changes)];
    start("/inbox", server);
    await screen.findByText("A fox who keeps a lighthouse");

    expect(create() !== null).toBe(offered);
  });

  it("starts one and shows its status in place of the button", async () => {
    const server = new FakeServer();
    server.inbox = [idea({ design_brief: true })];
    const answer = held();
    server.next("POST /api/inbox/fox-p/design", answer.answer);
    start("/inbox", server);
    await screen.findByText("A fox who keeps a lighthouse");
    expect(screen.queryByRole("heading", { name: "Design jobs" })).toBeNull();

    await userEvent.type(secretField()!, SECRET);
    await userEvent.click(create()!);
    await userEvent.click(create()!);

    expect(posts(server).map(({ url }) => url)).toEqual(["/api/inbox/fox-p/design"]);
    expect(posts(server)[0]!.headers["Authorization"]).toBe(`Bearer ${SECRET}`);
    expect(create()).toHaveAttribute("aria-disabled", "true");

    server.inbox = [idea({ design_brief: true, design_job: designJob() })];
    server.designJobs = [designJob()];
    await act(async () => answer.release(designJob(), 202));

    const shown = await screen.findAllByText(/Design paper-cut: Specification, round 1/);
    expect(shown[0]).toHaveTextContent("Waits for production.");
    expect(create()).toBeNull();
  });

  it("says beside the button why it could not be started", async () => {
    const server = new FakeServer();
    server.inbox = [idea({ design_brief: true })];
    server.next("POST /api/inbox/fox-p/design", () =>
      Promise.resolve(json({ detail: "the idea has left the inbox" }, 409)),
    );
    start("/inbox", server);
    await screen.findByText("A fox who keeps a lighthouse");

    await userEvent.type(secretField()!, SECRET);
    await userEvent.click(create()!);

    expect(await screen.findByText(/could not be started: the idea has left/)).toBeVisible();
  });

  it("lists the unfinished jobs with step, round and what they wait for", async () => {
    const server = new FakeServer();
    server.decisions = [decision({ id: 7, subject: "Design sea", step_run_id: null })];
    server.designJobs = [
      designJob({
        name: "moss",
        idea_slug: "a",
        step: "kit",
        round: 2,
        waiting_for: "plan",
        waits_until: "2030-01-01T12:00:00Z",
      }),
      designJob({
        name: "sea",
        idea_slug: "b",
        status: "asking",
        step: "approval",
        waiting_for: "owner",
        decision_id: 7,
      }),
    ];
    start("/inbox", server);

    expect(await screen.findByRole("heading", { name: "Design jobs" })).toBeVisible();
    expect(screen.getByText(/Design moss: Kit, round 2/)).toHaveTextContent(
      `Waits for the plan limit until ${new Date("2030-01-01T12:00:00Z").toLocaleString()}.`,
    );
    await userEvent.click(screen.getByRole("link", { name: "open the decision" }));

    const heading = await screen.findByRole("heading", { name: "Design sea" });
    expect(heading.closest("li")).toHaveFocus();
  });
});

describe("an idea held back by its design", () => {
  it("says that the design needs an image and links to it", async () => {
    const server = new FakeServer();
    server.inbox = [idea({ design_needs_image: "paper-dusk" })];
    start("/inbox", server);

    expect(await screen.findByText(/Its design needs an image/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Open the design" })).toHaveAttribute(
      "href",
      "/designs#design-paper-dusk",
    );
  });
});
