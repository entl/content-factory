import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Design } from "../src/factory/model";
import { design, FakeServer, json, start } from "./fakes";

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
