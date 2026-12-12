// The sidebar, as data (plan §7.1, Task 1.5). Items are shown by capability, never by role.
// Count badges arrive in V9 (`GET /projects/{id}/nav-counts`); until then items have no count.

export type NavItem = { key: string; label: string; href: string; active: boolean };
export type NavGroup = { key: string; label: string; items: NavItem[] };

type ItemSpec = { key: string; label: string; path: string; needs: string };
type GroupSpec = { key: string; label: string; items: ItemSpec[] };

// `path` is under /projects/:id; "" is the project's own page (the dashboard).
// Test Lab is visible with `view`; starting a run needs `execute` on the page itself.
const PROJECT_GROUPS: GroupSpec[] = [
  {
    key: "plan",
    label: "Plan",
    items: [
      { key: "dashboard", label: "Dashboard", path: "", needs: "view" },
      { key: "requirements", label: "Requirements", path: "/requirements", needs: "view" },
      { key: "test-plan", label: "Test Plan", path: "/test-plan", needs: "view" },
    ],
  },
  {
    key: "execute",
    label: "Execute",
    items: [
      { key: "test-lab", label: "Test Lab", path: "/test-lab", needs: "view" },
      { key: "defects", label: "Defects", path: "/defects", needs: "view" },
    ],
  },
  {
    key: "analyse",
    label: "Analyse",
    items: [
      { key: "reports", label: "Reports", path: "/reports", needs: "view" },
      { key: "gap-analysis", label: "Gap Analysis", path: "/gap-analysis", needs: "view" },
    ],
  },
  {
    key: "project",
    label: "Project",
    items: [{ key: "settings", label: "Team & environments", path: "/settings", needs: "view" }],
  },
];

const WORKSPACE_ITEMS: ItemSpec[] = [
  { key: "projects", label: "Projects", path: "/projects", needs: "" },
  { key: "people", label: "People & access", path: "/admin/users", needs: "manage_users" },
];

function isActive(location: string, href: string, exact: boolean): boolean {
  return exact ? location === href : location === href || location.startsWith(`${href}/`);
}

export function buildProjectNav(input: {
  projectId: string;
  location: string;
  capabilities: readonly string[];
}): NavGroup[] {
  const base = `/projects/${encodeURIComponent(input.projectId)}`;
  const can = new Set(input.capabilities);
  return PROJECT_GROUPS.map((group) => ({
    key: group.key,
    label: group.label,
    items: group.items
      .filter((item) => can.has(item.needs))
      .map((item) => {
        const href = base + item.path;
        return {
          key: item.key,
          label: item.label,
          href,
          active: isActive(input.location, href, item.path === ""),
        };
      }),
  })).filter((group) => group.items.length > 0);
}

export function buildWorkspaceNav(input: {
  location: string;
  capabilities: readonly string[];
}): NavItem[] {
  const can = new Set(input.capabilities);
  return WORKSPACE_ITEMS.filter((item) => item.needs === "" || can.has(item.needs)).map(
    (item) => ({
      key: item.key,
      label: item.label,
      href: item.path,
      active: isActive(input.location, item.path, false),
    }),
  );
}
