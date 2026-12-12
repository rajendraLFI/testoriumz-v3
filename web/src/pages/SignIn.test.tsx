import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, problem, renderApp } from "../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

async function signIn(email: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("SignIn", () => {
  it("shows a plain error for a wrong password", async () => {
    fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/login": problem(401, "wrong_credentials", "Wrong email or password"),
    });
    renderApp("/sign-in");
    await signIn("tess@example.com", "not the password");
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
    expect(window.location.pathname).toBe("/sign-in");
  });

  it("explains a pending account", async () => {
    fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/login": problem(403, "awaiting_approval"),
    });
    renderApp("/sign-in");
    await signIn("new@example.com", "a long enough password");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your account is waiting for an admin to approve it.",
    );
  });

  it("explains too many attempts", async () => {
    fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/login": problem(429, "too_many_attempts", "Too many failed sign-ins."),
    });
    renderApp("/sign-in");
    await signIn("tess@example.com", "x");
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many failed sign-ins.");
  });

  it("signs in and opens the projects page", async () => {
    const calls = fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/login": me("tester"),
      "GET /api/projects": page([]),
    });
    renderApp("/sign-in");
    await signIn("Tess@Example.com", "tester password 1");
    expect(await screen.findByRole("heading", { name: "Projects" })).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/api/auth/login");
    expect(login?.body).toEqual({ email: "Tess@Example.com", password: "tester password 1" });
    expect(login?.headers.get("X-Requested-With")).toBe("tp");
  });

  it("sends a signed-in user on to the projects page", async () => {
    fakeApi({ "GET /api/me": me("BA"), "GET /api/projects": page([]) });
    renderApp("/sign-in");
    expect(await screen.findByRole("heading", { name: "Projects" })).toBeInTheDocument();
  });
});
