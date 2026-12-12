import type { ReactNode } from "react";
import { Link, useLocation } from "wouter";

import type { ProjectOut } from "../api/generated/model";
import { useAuth } from "../auth/AuthProvider";
import { roleLabel } from "../auth/roles";
import { buildProjectNav, buildWorkspaceNav, type NavItem } from "../nav/projectNav";
import { Button, initials } from "./ui";

function NavLink({ item }: { item: NavItem }) {
  return (
    <Link
      href={item.href}
      aria-current={item.active ? "page" : undefined}
      className={`block rounded-sm px-3 py-1.5 text-sm font-medium ${
        item.active ? "bg-accent-soft text-accent-ink" : "text-fg-dim hover:bg-hover hover:text-fg"
      }`}
    >
      {item.label}
    </Link>
  );
}

/**
 * The page frame. Before a project is open the sidebar shows the workspace; inside a
 * project it shows the project's modules (plan §7.1).
 */
export function Shell({
  project,
  projectId,
  children,
}: {
  project?: ProjectOut | null;
  projectId?: string;
  children: ReactNode;
}) {
  const { user, signOut } = useAuth();
  const [location, navigate] = useLocation();
  const capabilities = user?.capabilities ?? [];

  return (
    <div className="flex h-full">
      <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-rail">
        <div className="px-5 py-4 text-sm font-bold uppercase tracking-wide text-brand-ink">
          Testoriumz
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-4 overflow-y-auto px-3">
          {projectId ? (
            <>
              <div>
                <NavLink
                  item={{ key: "all", label: "All projects", href: "/projects", active: false }}
                />
                {project ? (
                  <div className="mt-2 flex items-center gap-2 rounded-md bg-sunk px-3 py-2">
                    <span className="grid size-8 place-items-center rounded-sm bg-grad-blue text-xs font-bold text-white">
                      {initials(project.name)}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-fg">{project.name}</p>
                      <p className="truncate text-xs text-fg-faint">
                        {project.base_url ?? "no address yet"}
                      </p>
                    </div>
                  </div>
                ) : null}
              </div>
              {buildProjectNav({ projectId, location, capabilities }).map((group) => (
                <div key={group.key}>
                  <p className="px-3 pb-1 text-2xs font-semibold uppercase tracking-wide text-fg-faint">
                    {group.label}
                  </p>
                  {group.items.map((item) => (
                    <NavLink key={item.key} item={item} />
                  ))}
                </div>
              ))}
            </>
          ) : (
            <div>
              <p className="px-3 pb-1 text-2xs font-semibold uppercase tracking-wide text-fg-faint">
                Workspace
              </p>
              {buildWorkspaceNav({ location, capabilities }).map((item) => (
                <NavLink key={item.key} item={item} />
              ))}
            </div>
          )}
        </nav>
        {user ? (
          <div className="flex items-center gap-2 border-t border-line px-4 py-3">
            <span className="grid size-8 place-items-center rounded-pill bg-brand-ink text-xs font-bold text-white">
              {initials(user.name)}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">{user.name}</p>
              <p className="truncate text-xs text-fg-faint">{roleLabel(user.role)}</p>
            </div>
            <Button
              variant="ghost"
              onClick={() => {
                void signOut().then(() => navigate("/sign-in"));
              }}
            >
              Sign out
            </Button>
          </div>
        ) : null}
      </aside>
      <main className="min-w-0 flex-1 overflow-y-auto px-8 py-6">{children}</main>
    </div>
  );
}
