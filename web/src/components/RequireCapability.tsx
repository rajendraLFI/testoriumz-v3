import type { ReactNode } from "react";

import { useAuth } from "../auth/AuthProvider";

/**
 * Shows `children` only with the capability. The API checks every call as well; this only
 * keeps out of sight what the user cannot do.
 */
export function RequireCapability({
  capability,
  children,
  fallback = null,
}: {
  capability: string;
  children: ReactNode;
  fallback?: ReactNode;
}) {
  const { can } = useAuth();
  return <>{can(capability) ? children : fallback}</>;
}

export function NoAccess() {
  return (
    <section className="rounded-lg border border-line bg-card p-8 shadow-lift">
      <h1 className="text-lg font-semibold">No access</h1>
      <p className="mt-2 text-fg-dim">
        You do not have access to this page. Ask an admin if you need it.
      </p>
    </section>
  );
}
