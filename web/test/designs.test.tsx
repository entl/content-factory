import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Design } from "../src/factory/model";
import { design, designJob, FakeServer, json, start } from "./fakes";

const stills = (from: number) => [
  { id: from, kind: "still" as const, source: null },
  { id: from + 1, kind: "still" as const, source: null },
];

const LIBRARY: Design[] = [
  design({ id: "lamp", name: "Lamp", description: "Warm light", pictures: stills(1) }),
  design({ id: "moss", name: "Moss", description: "Green", pictures: stills(3) }),
  design({ id: "ink", name: "Ink", description: "Black lines", status: "proposed" }),
  design({ id: "chalk", name: "Chalk", description: "Old board", status: "archived" }),
];

async function shown(designs: Design[]) {
  const server = new FakeServer();
  server.designs = designs;
  start("/designs", server);
  await screen.findByRole("heading", { name: designs[0]!.name });
}

const card = (name: string) => within(screen.getByRole("article", { name }));

describe("the designs page", () => {
  it("is in the navigation and shows name, description and status", async () => {
    await shown(LIBRARY);

    expect(screen.getByRole("link", { name: "Designs" })).toHaveAttribute("aria-current", "page");
    for (const [name, description, status] of [
      ["Lamp", "Warm light", "Ready"],
      ["Moss", "Green", "Ready"],
      ["Ink", "Black lines", "Proposed"],
      ["Chalk", "Old board", "Archived"],
    ] as const) {
      expect(card(name).getByText(description)).toBeVisible();
      expect(card(name).getByText(status)).toBeVisible();
    }
    const archived = within(screen.getByRole("region", { name: "Archived" }));
    expect(archived.getAllByRole("article")).toHaveLength(1);
    expect(archived.getByRole("article", { name: "Chalk" })).toBeVisible();
  });

  it("has no Archived section without archived designs", async () => {
    await shown([design({ status: "being_made" })]);

    expect(screen.getByText("Being made")).toBeVisible();
    expect(screen.queryByRole("region", { name: "Archived" })).not.toBeInTheDocument();
  });

  it("keeps our stills and the references apart", async () => {
    await shown([
      design({
        name: "Lamp",
        pictures: [
          ...stills(1),
          { id: 3, kind: "reference", source: "https://example.com/lamp" },
          { id: 4, kind: "reference", source: "javascript:alert(1)" },
        ],
      }),
    ]);

    const ours = within(screen.getByRole("list", { name: "Our stills" }));
    const theirs = within(screen.getByRole("list", { name: "References" }));
    expect(ours.getAllByRole("img").map((each) => each.getAttribute("alt"))).toEqual([
      "Lamp: still 1",
      "Lamp: still 2",
    ]);
    expect(ours.queryByText("Reference")).not.toBeInTheDocument();
    expect(ours.queryByRole("link")).not.toBeInTheDocument();
    expect(theirs.getByRole("img", { name: "Lamp: reference 1" })).toHaveAttribute(
      "src",
      "/api/designs/paper-cut/pictures/3",
    );
    expect(theirs.getAllByText("Reference")).toHaveLength(2);
    expect(theirs.getByRole("link")).toHaveAttribute("href", "https://example.com/lamp");
    expect(theirs.getByText("javascript:alert(1)")).toBeVisible();
    expect(screen.queryByText("Image missing")).not.toBeInTheDocument();
  });

  it("says that a design has no picture, and that one did not load", async () => {
    await shown([
      design({ id: "a", name: "Bare" }),
      design({ id: "b", name: "Full", pictures: stills(1) }),
    ]);

    expect(card("Bare").getByText("Image missing")).toBeVisible();
    expect(card("Full").queryByText("Image missing")).not.toBeInTheDocument();
    fireEvent.error(card("Full").getByRole("img", { name: "Full: still 1" }));
    expect(card("Full").getByText("Could not load Full: still 1.")).toBeVisible();
    expect(card("Full").getAllByRole("img")).toHaveLength(1);
  });

  it("shows loading, a failed read and an empty library", async () => {
    const server = new FakeServer();
    server.next("GET /api/designs", () => Promise.resolve(json({}, 503)));
    start("/designs", server);
    expect(screen.getByText("Loading…")).toBeVisible();

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByText("There are no designs yet.")).toBeVisible();
  });
});

describe("changing the library", () => {
  const SECRET = "s".repeat(32);
  const posts = (server: FakeServer) => server.sent.filter(({ method }) => method === "POST");

  async function open(...designs: Design[]) {
    sessionStorage.setItem("content-factory.owner-secret", SECRET);
    const server = new FakeServer();
    server.designs = designs;
    start("/designs", server);
    await screen.findByRole("heading", { name: designs[0]!.name });
    return server;
  }

  it("builds a proposed design that has a picture, and says what it uses", async () => {
    const server = await open(
      design({ id: "ink", name: "Ink", status: "proposed", pictures: stills(1) }),
      design({ id: "bare", name: "Bare", status: "proposed" }),
    );

    expect(card("Bare").queryByRole("button", { name: "Build: Bare" })).not.toBeInTheDocument();
    expect(card("Bare").getByText(/cannot be built without a picture/)).toBeVisible();
    expect(card("Ink").getByText("Building uses the Claude plan.")).toBeVisible();
    await userEvent.click(card("Ink").getByRole("button", { name: "Build: Ink" }));

    expect(posts(server).map(({ url }) => url)).toEqual(["/api/designs/ink/build"]);
  });

  it("links the open question of a design that is being made", async () => {
    await open(
      design({
        name: "Ink",
        status: "being_made",
        job: designJob({ waiting_for: "owner", decision_id: 4 }),
      }),
    );

    expect(card("Ink").getByRole("link", { name: "open the decision" })).toHaveAttribute(
      "href",
      "/decisions#decision-4",
    );
  });

  it("renames, adds a picture, archives and restores", async () => {
    const server = await open(
      design({ id: "lamp", name: "Lamp", pictures: stills(1) }),
      design({ id: "chalk", name: "Chalk", status: "archived" }),
    );
    const picture = new File(["x"], "a.png", { type: "image/png" });

    await userEvent.click(card("Lamp").getByRole("button", { name: "Edit: Lamp" }));
    await userEvent.type(card("Lamp").getByLabelText("Description"), "Warm");
    await userEvent.click(card("Lamp").getByRole("button", { name: "Save" }));
    await userEvent.upload(card("Lamp").getByLabelText("Add a picture"), picture);
    await userEvent.upload(card("Lamp").getByLabelText("Replace Lamp: still 1"), picture);
    await userEvent.click(card("Lamp").getByRole("button", { name: "Archive: Lamp" }));
    await userEvent.click(card("Chalk").getByRole("button", { name: "Restore: Chalk" }));

    expect(posts(server).map(({ url }) => url)).toEqual([
      "/api/designs/lamp",
      "/api/designs/lamp/pictures",
      "/api/designs/lamp/pictures/1",
      "/api/designs/lamp/archive",
      "/api/designs/chalk/restore",
    ]);
    expect(JSON.parse(posts(server)[0]!.body!)).toEqual({ name: "Lamp", description: "Warm" });
    expect(posts(server)[1]!.body).toBeInstanceOf(File);
  });

  it("proposes a design and shows why a change was refused", async () => {
    const server = await open(design({ id: "lamp", name: "Lamp" }));
    server.next("POST /api/designs/lamp/archive", () =>
      Promise.resolve(json({ detail: "a serial waits for the design" }, 409)),
    );

    await userEvent.click(card("Lamp").getByRole("button", { name: "Archive: Lamp" }));
    expect(card("Lamp").getByRole("status")).toHaveTextContent("a serial waits for the design");

    await userEvent.click(screen.getByRole("button", { name: "Propose a design" }));
    for (const label of ["Name", "Description", "Look", "Colours", "Lettering", "Motion"]) {
      await userEvent.type(screen.getByRole("textbox", { name: label }), label);
    }
    await userEvent.type(
      screen.getByRole("textbox", { name: "Links, one on each line" }),
      "https://example.com/a{Enter}{Enter}",
    );
    await userEvent.click(screen.getByRole("button", { name: "Add proposed design" }));

    expect(JSON.parse(posts(server).at(-1)!.body!)).toMatchObject({
      name: "Name",
      motion: "Motion",
      links: ["https://example.com/a"],
    });
  });
});
