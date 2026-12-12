import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, me, page, problem, renderApp } from "../../test/fakeApi";

afterEach(() => vi.unstubAllGlobals());

function user(id: string, name: string, status: string, role = "user", revision = `rev-${id}`) {
  return {
    id,
    email: `${id}@example.com`,
    name,
    role,
    status,
    created_at: "2026-12-12T09:00:00Z",
    approved_by: null,
    approved_at: null,
    revision,
  };
}

describe("admin Users", () => {
  it("lists pending users first and approves with the role and revision", async () => {
    const nina = user("n1", "Nina New", "pending");
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/admin/users": (call) =>
        page(call.query.get("status") === "pending" ? [nina] : [nina, user("t1", "Tess", "active")]),
      "POST /api/admin/users/n1/approve": [200, { ...nina, status: "active", role: "tester" }],
    });
    renderApp("/admin/users");
    const row = (await screen.findByText("Nina New")).closest("tr");
    if (!row) throw new Error("no row");
    fireEvent.change(within(row).getByLabelText("Role for Nina New"), {
      target: { value: "tester" },
    });
    fireEvent.click(within(row).getByRole("button", { name: "Approve Nina New" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Nina New is approved as Tester.");
    const approve = calls.find((c) => c.path === "/api/admin/users/n1/approve");
    expect(approve?.body).toEqual({ role: "tester" });
    expect(approve?.headers.get("If-Match")).toBe("rev-n1");
  });

  it("explains a stale revision and reloads the list", async () => {
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/admin/users": page([user("n1", "Nina New", "pending")]),
      "POST /api/admin/users/n1/approve": problem(
        409,
        "version_changed",
        "This item changed since you loaded it. Reload it and try again.",
      ),
    });
    renderApp("/admin/users");
    fireEvent.click(await screen.findByRole("button", { name: "Approve Nina New" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Someone else changed this user. The list is reloaded; check it and try again.",
    );
    expect(calls.filter((c) => c.path === "/api/admin/users").length).toBeGreaterThanOrEqual(2);
  });

  it("disables an active user", async () => {
    const tess = user("t1", "Tess Tester", "active", "tester");
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/admin/users": page([tess]),
      "PATCH /api/admin/users/t1": [200, { ...tess, status: "disabled" }],
    });
    renderApp("/admin/users");
    fireEvent.click(await screen.findByRole("button", { name: "Disable Tess Tester" }));
    await screen.findByRole("status");
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toEqual({ status: "disabled" });
    expect(patch?.headers.get("If-Match")).toBe("rev-t1");
  });

  it("names the roles with the API's labels", async () => {
    fakeApi({
      "GET /api/me": me("admin", { user: "Reader" }),
      "GET /api/admin/users": page([user("t1", "Tess", "active", "tester")]),
    });
    renderApp("/admin/users");
    const select = await screen.findByLabelText("Role for Tess");
    const options = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Reader", "Tester", "Business analyst", "Admin"]);
  });

  it("shows why the last admin cannot be demoted", async () => {
    fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/admin/users": page([user("a1", "Ada Admin", "active", "admin")]),
      "PATCH /api/admin/users/a1": problem(
        409,
        "last_admin",
        "The last active admin cannot be demoted or disabled",
      ),
    });
    renderApp("/admin/users");
    fireEvent.change(await screen.findByLabelText("Role for Ada Admin"), {
      target: { value: "user" },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The last active admin cannot be demoted or disabled",
    );
  });

  it("sets a temporary password", async () => {
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/admin/users": page([user("t1", "Tess Tester", "active", "tester")]),
      "POST /api/admin/users/t1/password": [204],
    });
    renderApp("/admin/users");
    fireEvent.click(await screen.findByRole("button", { name: "Set password for Tess Tester" }));
    fireEvent.change(screen.getByLabelText("Temporary password for Tess Tester"), {
      target: { value: "temporary password 1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save password for Tess Tester" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Tess Tester has a new temporary password and was signed out everywhere.",
    );
    expect(calls.find((c) => c.path === "/api/admin/users/t1/password")?.body).toEqual({
      password: "temporary password 1",
    });
  });
});
