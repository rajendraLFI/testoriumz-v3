import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, problem, project, renderApp } from "../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

const MODULES = [
  "Dashboard",
  "Requirements",
  "Test Plan",
  "Test Lab",
  "Defects",
  "Reports",
  "Gap Analysis",
];

function api(role: string) {
  return fakeApi({
    "GET /api/me": me(role),
    "GET /api/projects": page([project("p1", "Demo shop")]),
    "POST /api/projects/p1/runs": problem(501, "not_implemented", "Runs arrive in stage V4"),
    "POST /api/auth/logout": [204],
  });
}

const navLinks = async () =>
  within(await screen.findByRole("navigation", { name: "Main" }))
    .getAllByRole("link")
    .map((a) => a.textContent);

describe("Shell", () => {
  it("shows People & access to an admin only", async () => {
    api("admin");
    renderApp("/projects");
    expect(await navLinks()).toContain("People & access");
  });

  it.each(["BA", "tester", "user"])("hides People & access from a %s", async (role) => {
    api(role);
    renderApp("/projects");
    expect(await navLinks()).not.toContain("People & access");
  });

  it("swaps the sidebar for the project's seven modules", async () => {
    api("BA");
    renderApp("/projects/p1");
    const links = await navLinks();
    for (const module of MODULES) expect(links).toContain(module);
    expect(links).toContain("All projects");
  });

  it("shows the signed-in user's name and role", async () => {
    api("BA");
    renderApp("/projects");
    expect(await screen.findByText("Bea Analyst")).toBeInTheDocument();
    expect(screen.getByText("Business analyst")).toBeInTheDocument();
  });

  it("shows the role label the API gives, not one of its own", async () => {
    fakeApi({
      "GET /api/me": me("BA", { BA: "Test lead" }),
      "GET /api/projects": page([]),
    });
    renderApp("/projects");
    expect(await screen.findByText("Test lead")).toBeInTheDocument();
    expect(screen.queryByText("Business analyst")).not.toBeInTheDocument();
  });

  it("gives a BA no run button in Test Lab", async () => {
    api("BA");
    renderApp("/projects/p1/test-lab");
    await screen.findByRole("heading", { name: "Test Lab" });
    expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
  });

  it("lets a tester start a run, sent with the project id", async () => {
    const calls = api("tester");
    renderApp("/projects/p1/test-lab");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Runs arrive in stage V4");
    const run = calls.find((c) => c.path === "/api/projects/p1/runs");
    expect(run?.headers.get("X-Project-Id")).toBe("p1");
  });

  it("signs out and returns to sign-in", async () => {
    const calls = api("tester");
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/auth/logout")).toBe(true);
  });

  it("keeps a non-admin out of the admin page", async () => {
    api("tester");
    renderApp("/admin/users");
    expect(await screen.findByText(/You do not have access to this page/)).toBeInTheDocument();
  });
});
