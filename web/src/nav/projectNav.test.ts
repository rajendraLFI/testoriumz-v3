import { describe, expect, it } from "vitest";

import { buildProjectNav, buildWorkspaceNav } from "./projectNav";

const nav = (capabilities: string[], location = "/projects/p1") =>
  buildProjectNav({ projectId: "p1", location, capabilities });

const SEVEN = [
  "Dashboard",
  "Requirements",
  "Test Plan",
  "Test Lab",
  "Defects",
  "Reports",
  "Gap Analysis",
];

describe("buildProjectNav", () => {
  it("groups the seven modules as Plan, Execute and Analyse", () => {
    const groups = nav(["view"]);
    expect(groups.map((g) => g.label)).toEqual(["Plan", "Execute", "Analyse", "Project"]);
    expect(groups.slice(0, 3).flatMap((g) => g.items.map((i) => i.label))).toEqual(SEVEN);
  });

  it("every role with view sees the same seven modules", () => {
    const modules = (caps: string[]) =>
      nav(caps)
        .slice(0, 3)
        .flatMap((g) => g.items.map((i) => i.label));
    expect(modules(["view", "manage_requirements", "manage_members"])).toEqual(SEVEN);
    expect(modules(["view", "execute", "manage_credentials"])).toEqual(SEVEN);
    expect(modules(["view"])).toEqual(SEVEN);
  });

  it("shows nothing without view", () => {
    expect(nav([])).toEqual([]);
  });

  it("links every item under the project", () => {
    const hrefs = nav(["view"]).flatMap((g) => g.items.map((i) => i.href));
    expect(hrefs[0]).toBe("/projects/p1");
    expect(hrefs.slice(1).every((h) => h.startsWith("/projects/p1/"))).toBe(true);
  });

  it("marks the dashboard active only on the bare project path", () => {
    const active = (location: string) =>
      nav(["view"], location)
        .flatMap((g) => g.items)
        .filter((i) => i.active)
        .map((i) => i.key);
    expect(active("/projects/p1")).toEqual(["dashboard"]);
    expect(active("/projects/p1/defects")).toEqual(["defects"]);
    expect(active("/projects/p1/test-lab/runs")).toEqual(["test-lab"]);
    expect(active("/projects/p2/defects")).toEqual([]);
  });

  it("has no count badges before V9", () => {
    const items = nav(["view"]).flatMap((g) => g.items);
    expect(items.some((i) => "count" in i)).toBe(false);
  });
});

describe("buildWorkspaceNav", () => {
  const labels = (capabilities: string[]) =>
    buildWorkspaceNav({ location: "/projects", capabilities }).map((i) => i.label);

  it("shows Projects to everyone and People & access only with manage_users", () => {
    expect(labels(["view"])).toEqual(["Projects"]);
    expect(labels(["view", "execute", "manage_members"])).toEqual(["Projects"]);
    expect(labels(["view", "manage_users"])).toEqual(["Projects", "People & access"]);
  });

  it("marks the active item", () => {
    const items = buildWorkspaceNav({ location: "/admin/users", capabilities: ["manage_users"] });
    expect(items.filter((i) => i.active).map((i) => i.key)).toEqual(["people"]);
  });
});
