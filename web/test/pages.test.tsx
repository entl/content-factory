import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { FakeServer, json, start } from "./fakes";

describe("the layout", () => {
  it("marks the current page and switches between pages", async () => {
    start("/");
    const board = screen.getByRole("link", { name: "Board" });
    expect(board).toHaveAttribute("aria-current", "page");

    await userEvent.click(screen.getByRole("link", { name: "Inbox" }));

    expect(screen.getByRole("link", { name: "Inbox" })).toHaveAttribute("aria-current", "page");
    expect(board).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("heading", { level: 1, name: "Inbox" })).toBeVisible();
    expect(document.title).toBe("Inbox - content-factory");
  });

  it("says that an unknown page does not exist", () => {
    start("/nonsense");
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
    expect(screen.getByRole("navigation")).toBeVisible();
    expect(document.title).toBe("Page not found - content-factory");
  });
});

describe.each([
  ["/", "GET /api/board", /No serials yet/],
  ["/inbox", "GET /api/inbox", /The inbox is empty/],
] as const)("the states of %s", (path, request, empty) => {
  it("shows loading, an error with a way to read again, and empty", async () => {
    const server = new FakeServer();
    server.next(request, () => Promise.resolve(json({ detail: "no database" }, 503)));
    start(path, server);
    expect(screen.getByText("Loading…")).toBeVisible();

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByText(empty)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(server.count(request)).toBe(2);
  });

  it("keeps the data when a later read fails", async () => {
    const server = new FakeServer();
    const { stream } = start(path, server);
    await screen.findByText(empty);
    server.next(request, () => Promise.reject(new TypeError("offline")));

    stream().emit("changed");

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not update");
    expect(screen.getByText(empty)).toBeVisible();
  });
});
