import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, problem, project, renderApp } from "../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

const member = (id: string, name: string, role: string) => ({
  user_id: id,
  email: `${id}@example.com`,
  name,
  role,
  added_at: "2026-12-12T09:00:00Z",
});
const environment = (id: string, name: string, restricted = false) => ({
  id,
  name,
  base_url: `https://${id}.example.com`,
  restricted,
  created_at: "2026-12-12T09:00:00Z",
});

function api(role: string, extra: Record<string, Parameters<typeof fakeApi>[0][string]> = {}) {
  return fakeApi({
    "GET /api/me": me(role),
    "GET /api/projects": page([project("p1", "Demo shop")]),
    "GET /api/projects/p1/members": page([member("u-BA", "Bea Analyst", "BA")]),
    "GET /api/projects/p1/environments": page([environment("e1", "Staging", true)]),
    "GET /api/admin/users": page([
      {
        id: "t1",
        email: "tess@example.com",
        name: "Tess Tester",
        role: "tester",
        status: "active",
        created_at: "2026-12-12T09:00:00Z",
        approved_by: null,
        approved_at: null,
        revision: "r",
      },
    ]),
    ...extra,
  });
}

describe("Team & environments", () => {
  it("shows members and environments read-only to a tester", async () => {
    api("tester");
    renderApp("/projects/p1/settings");
    expect(await screen.findByText("Bea Analyst")).toBeInTheDocument();
    expect(await screen.findByText("Staging")).toBeInTheDocument();
    expect(screen.getByText("Restricted")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add member|Remove|Add environment/ })).toBeNull();
  });

  it("lets an admin add a member from the active users", async () => {
    const calls = api("admin", {
      "POST /api/projects/p1/members": [201, member("t1", "Tess Tester", "tester")],
    });
    renderApp("/projects/p1/settings");
    await screen.findByRole("option", { name: /Tess Tester/ });
    fireEvent.change(screen.getByLabelText("Person to add"), { target: { value: "t1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Tess Tester was added.");
    const add = calls.find((c) => c.method === "POST" && c.path === "/api/projects/p1/members");
    expect(add?.body).toEqual({ user_id: "t1" });
    expect(add?.headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("lets a BA add a member by email", async () => {
    const calls = api("BA", {
      "POST /api/projects/p1/members": [201, member("t1", "Tess Tester", "tester")],
    });
    renderApp("/projects/p1/settings");
    expect(screen.queryByLabelText("Person to add")).toBeNull();
    fireEvent.change(await screen.findByLabelText("Email of the person to add"), {
      target: { value: "tess@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Tess Tester was added.");
    const add = calls.find((c) => c.method === "POST" && c.path === "/api/projects/p1/members");
    expect(add?.body).toEqual({ email: "tess@example.com" });
    expect(calls.some((c) => c.path === "/api/admin/users")).toBe(false);
  });

  it("tells a BA when no account has that email", async () => {
    api("BA", { "POST /api/projects/p1/members": problem(404, "user_not_found", "No such user") });
    renderApp("/projects/p1/settings");
    fireEvent.change(await screen.findByLabelText("Email of the person to add"), {
      target: { value: "nobody@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No account uses nobody@example.com. They must register first.",
    );
  });

  it("sends a corrected retry with a new key, so it is not refused as a reused key", async () => {
    const calls = api("BA", {
      "POST /api/projects/p1/members": (call) =>
        (call.body as { email: string }).email === "tess@example.com"
          ? [201, member("t1", "Tess Tester", "tester")]
          : problem(404, "user_not_found"),
    });
    renderApp("/projects/p1/settings");
    const field = await screen.findByLabelText("Email of the person to add");
    fireEvent.change(field, { target: { value: "tes@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    await screen.findByRole("alert");
    fireEvent.change(field, { target: { value: "tess@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Tess Tester was added.");
    const keys = calls
      .filter((c) => c.method === "POST")
      .map((c) => c.headers.get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).not.toBe(keys[1]);
  });

  it("removes a member", async () => {
    const calls = api("admin", { "DELETE /api/projects/p1/members/u-BA": [204] });
    renderApp("/projects/p1/settings");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Bea Analyst" }));
    await screen.findByRole("status");
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });

  it("adds an environment and shows the API's error", async () => {
    api("admin", {
      "POST /api/projects/p1/environments": problem(
        409,
        "environment_exists",
        "This project already has an environment with that name",
      ),
    });
    renderApp("/projects/p1/settings");
    const form = (await screen.findByRole("button", { name: "Add environment" })).closest("form");
    if (!form) throw new Error("no form");
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Staging" } });
    fireEvent.change(within(form).getByLabelText("Address"), {
      target: { value: "https://s.example.com" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add environment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already has an environment");
  });

  it("offers Restricted only to an admin", async () => {
    api("admin");
    renderApp("/projects/p1/settings");
    expect(await screen.findByLabelText("Restricted (admins only)")).toBeInTheDocument();
  });

  it("shows a tester that masking is on, without a switch", async () => {
    api("tester");
    renderApp("/projects/p1/settings");
    expect(await screen.findByText("Privacy")).toBeInTheDocument();
    expect(screen.getByText(/masked before any AI call/)).toBeInTheDocument();
    expect(screen.getByText("On")).toBeInTheDocument();
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("lets an admin turn masking off and back on", async () => {
    let enabled = true;
    const calls = api("admin", {
      "GET /api/projects": () => [200, { items: [project("p1", "Demo shop", "requirements", enabled)], next_cursor: null }],
      "PUT /api/projects/p1/privacy-mask": (call) => {
        enabled = (call.body as { enabled: boolean }).enabled;
        return [200, project("p1", "Demo shop", "requirements", enabled)];
      },
    });
    renderApp("/projects/p1/settings");
    const toggle = await screen.findByRole("switch", { name: /Mask personal data/ });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    expect(await screen.findByRole("status")).toHaveTextContent("Masking is off for Demo shop.");
    expect(await screen.findByText("Off")).toBeInTheDocument();
    expect(screen.getByText(/go to the AI as they are/)).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.path).toBe("/api/projects/p1/privacy-mask");
    expect(put?.body).toEqual({ enabled: false });
    fireEvent.click(screen.getByRole("switch", { name: /Mask personal data/ }));
    expect(await screen.findByRole("status")).toHaveTextContent("Masking is on for Demo shop.");
  });

  it("shows the error when the switch is refused", async () => {
    api("admin", {
      "PUT /api/projects/p1/privacy-mask": problem(403, "admin_only", "Only an admin can change the privacy mask"),
    });
    renderApp("/projects/p1/settings");
    fireEvent.click(await screen.findByRole("switch", { name: /Mask personal data/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only an admin can change the privacy mask");
  });
});
