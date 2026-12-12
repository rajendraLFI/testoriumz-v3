import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, project, renderApp } from "../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

describe("Projects", () => {
  it("shows exactly the projects the API returns, grouped by next module", async () => {
    fakeApi({
      "GET /api/me": me("tester"),
      "GET /api/projects": page([
        project("p1", "Demo shop", "requirements"),
        project("p2", "Bank portal", "test_lab"),
      ]),
    });
    renderApp("/projects");
    const shop = await screen.findByRole("link", { name: /Demo shop/ });
    expect(shop).toHaveAttribute("href", "/projects/p1");
    const lab = screen.getByRole("region", { name: "Test Lab" });
    expect(within(lab).getByRole("link", { name: /Bank portal/ })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Demo shop|Bank portal/ })).toHaveLength(2);
  });

  it("shows each project's status line on its card", async () => {
    fakeApi({
      "GET /api/me": me("tester"),
      "GET /api/projects": page([
        project("p1", "Demo shop", "test_plan", true, "9 of 12 cases approved"),
      ]),
    });
    renderApp("/projects");
    const card = await screen.findByRole("link", { name: /Demo shop/ });
    expect(card).toHaveTextContent("9 of 12 cases approved");
  });

  it("says so when the user has no projects", async () => {
    fakeApi({ "GET /api/me": me("tester"), "GET /api/projects": page([]) });
    renderApp("/projects");
    expect(await screen.findByText(/You are not in any project yet/)).toBeInTheDocument();
  });

  it("loads the next page with the cursor", async () => {
    const calls = fakeApi({
      "GET /api/me": me("tester"),
      "GET /api/projects": (call) =>
        call.query.get("cursor") === "c1"
          ? page([project("p2", "Second")])
          : page([project("p1", "First")], "c1"),
    });
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByRole("link", { name: /Second/ })).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/api/projects")).toHaveLength(2);
  });

  it("offers New project only with manage_projects", async () => {
    fakeApi({ "GET /api/me": me("tester"), "GET /api/projects": page([]) });
    renderApp("/projects");
    await screen.findByRole("heading", { name: "Projects" });
    expect(screen.queryByRole("button", { name: "New project" })).not.toBeInTheDocument();
  });

  it("creates a project with its first environment, once, with one key", async () => {
    const created = project("p9", "Gift shop");
    const listed: unknown[] = [];
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/projects": () => page(listed),
      "POST /api/projects": () => {
        listed.splice(0, listed.length, created);
        return [201, created];
      },
    });
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "New project" }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    fireEvent.change(within(dialog).getByLabelText("Project name"), {
      target: { value: "Gift shop" },
    });
    fireEvent.change(within(dialog).getByLabelText("Environment address"), {
      target: { value: "https://staging.gift.example.com" },
    });
    const create = within(dialog).getByRole("button", { name: "Create project" });
    fireEvent.click(create);
    fireEvent.click(create);
    expect(await screen.findByRole("heading", { name: "Gift shop" })).toBeInTheDocument();
    const posts = calls.filter((c) => c.method === "POST" && c.path === "/api/projects");
    expect(posts).toHaveLength(1);
    expect(posts[0]?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(posts[0]?.body).toEqual({
      name: "Gift shop",
      environment: { name: "Staging", base_url: "https://staging.gift.example.com" },
    });
    expect(window.location.pathname).toBe("/projects/p9");
  });
});
