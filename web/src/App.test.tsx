import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, problem, project, renderApp } from "./test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("sends a visitor without a session to the sign-in page", async () => {
    fakeApi({ "GET /api/me": problem(401, "not_signed_in") });
    renderApp("/projects");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/sign-in");
  });

  it("opens the projects page at the root for a signed-in user", async () => {
    fakeApi({ "GET /api/me": me("tester"), "GET /api/projects": page([]) });
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Projects" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/projects");
  });

  it("goes back to sign-in when a later call answers 401", async () => {
    let signedIn = true;
    fakeApi({
      "GET /api/me": () => (signedIn ? me("tester") : problem(401, "not_signed_in")),
      "GET /api/projects": () => {
        signedIn = false;
        return problem(401, "not_signed_in");
      },
    });
    renderApp("/projects");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows a not-found page for an unknown address", async () => {
    fakeApi({ "GET /api/me": me("tester") });
    renderApp("/nowhere");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it("uses the projects list to name the open project", async () => {
    fakeApi({ "GET /api/me": me("tester"), "GET /api/projects": page([project("p1", "Demo shop")]) });
    renderApp("/projects/p1");
    expect(await screen.findByText("Demo shop", { selector: "aside *" })).toBeInTheDocument();
  });
});
