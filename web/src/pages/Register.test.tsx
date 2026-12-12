import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, problem, renderApp } from "../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

async function fill(name: string, email: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
}

describe("Register", () => {
  it("shows the pending message after registering", async () => {
    const calls = fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/register": [202, { status: "pending" }],
    });
    renderApp("/register");
    await fill("Nina New", "nina@example.com", "a long enough password");
    expect(await screen.findByRole("heading", { name: "Waiting for approval" })).toBeInTheDocument();
    expect(screen.getByText(/An admin must approve your account/)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/auth/register")?.body).toEqual({
      name: "Nina New",
      email: "nina@example.com",
      password: "a long enough password",
    });
  });

  it("shows the API's reason for a weak password", async () => {
    fakeApi({
      "GET /api/me": problem(401, "not_signed_in"),
      "POST /api/auth/register": problem(422, "weak_password", "Use 12 to 256 characters"),
    });
    renderApp("/register");
    await fill("Nina New", "nina@example.com", "short");
    expect(await screen.findByRole("alert")).toHaveTextContent("Use 12 to 256 characters");
  });

  it("links back to sign-in", async () => {
    fakeApi({ "GET /api/me": problem(401, "not_signed_in") });
    renderApp("/register");
    fireEvent.click(await screen.findByRole("link", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});
