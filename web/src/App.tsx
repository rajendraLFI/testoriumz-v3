import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, Redirect, Route, Switch } from "wouter";

import { AuthProvider, useAuth } from "./auth/AuthProvider";
import { NoAccess, RequireCapability } from "./components/RequireCapability";
import { Shell } from "./components/Shell";
import { Users } from "./pages/admin/Users";
import { ProjectArea } from "./pages/ProjectArea";
import { Projects } from "./pages/Projects";
import { Register } from "./pages/Register";
import { SignIn } from "./pages/SignIn";

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 10_000 },
    },
  });
}

function Loading() {
  return <p className="p-8 text-fg-dim">Loading…</p>;
}

/** Pages for signed-in users. Without a session: the sign-in page. */
function SignedIn({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  if (user === undefined) return <Loading />;
  if (user === null) return <Redirect to="/sign-in" replace />;
  return <>{children}</>;
}

/** Sign-in and register. With a session: the projects page. */
function SignedOut({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  if (user === undefined) return <Loading />;
  if (user) return <Redirect to="/projects" replace />;
  return <>{children}</>;
}

function NotFound() {
  return (
    <main className="grid min-h-full place-items-center p-6">
      <section className="text-center">
        <h1 className="text-lg font-semibold">Page not found</h1>
        <p className="mt-2 text-fg-dim">
          <Link href="/projects" className="text-accent-ink underline">
            Go to your projects
          </Link>
        </p>
      </section>
    </main>
  );
}

function Routes() {
  return (
    <Switch>
      <Route path="/sign-in">
        <SignedOut>
          <SignIn />
        </SignedOut>
      </Route>
      <Route path="/register">
        <SignedOut>
          <Register />
        </SignedOut>
      </Route>
      <Route path="/">
        <Redirect to="/projects" replace />
      </Route>
      <Route path="/projects">
        <SignedIn>
          <Shell>
            <Projects />
          </Shell>
        </SignedIn>
      </Route>
      <Route path="/projects/:id/:module?">
        {(params) => (
          <SignedIn>
            <ProjectArea projectId={params.id} module={params.module} />
          </SignedIn>
        )}
      </Route>
      <Route path="/admin/users">
        <SignedIn>
          <Shell>
            <RequireCapability capability="manage_users" fallback={<NoAccess />}>
              <Users />
            </RequireCapability>
          </Shell>
        </SignedIn>
      </Route>
      <Route component={NotFound} />
    </Switch>
  );
}

export function App({ queryClient }: { queryClient?: QueryClient }) {
  const [client] = useState(() => queryClient ?? makeQueryClient());
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <Routes />
      </AuthProvider>
    </QueryClientProvider>
  );
}
