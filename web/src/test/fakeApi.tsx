// A fake API for page tests: `fetch` answers from a table of "METHOD /path" routes and
// records every call. Bodies and problems follow the real API's shapes.
import { QueryClient } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { vi } from "vitest";

import { App } from "../App";

export type Call = {
  method: string;
  path: string;
  query: URLSearchParams;
  headers: Headers;
  body: unknown;
};
type Reply = [number, unknown?];
type Route = Reply | ((call: Call) => Reply);

export function problem(status: number, code: string, detail = "Problem"): Reply {
  return [
    status,
    { type: `urn:testoriumz:problem:${code}`, title: "", status, detail, code, details: {} },
  ];
}

export function fakeApi(routes: Record<string, Route>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, "http://localhost");
      const call: Call = {
        method: init.method ?? "GET",
        path: url.pathname,
        query: url.searchParams,
        headers: new Headers(init.headers),
        body:
          typeof init.body === "string"
            ? (JSON.parse(init.body) as unknown)
            : init.body instanceof FormData
              ? init.body
              : undefined,
      };
      calls.push(call);
      const route = routes[`${call.method} ${call.path}`];
      const [status, json] = route
        ? typeof route === "function"
          ? route(call)
          : route
        : problem(404, "not_found", `No fake route for ${call.method} ${call.path}`);
      if (json instanceof Blob)
        return new Response(json, { status, headers: { "content-type": json.type } });
      return new Response(json === undefined ? null : JSON.stringify(json), {
        status,
        headers: {
          "content-type": status >= 400 ? "application/problem+json" : "application/json",
        },
      });
    }),
  );
  return calls;
}

// The capability matrix, as test data (the real one is the API's).
export const CAPS: Record<string, string[]> = {
  admin: [
    "view",
    "manage_requirements",
    "generate_plan",
    "explore",
    "execute",
    "edit_cases",
    "manage_projects",
    "manage_members",
    "manage_credentials",
    "manage_integrations",
    "manage_users",
  ],
  BA: ["view", "manage_requirements", "generate_plan", "edit_cases", "manage_members"],
  tester: ["view", "generate_plan", "explore", "execute", "edit_cases", "manage_credentials"],
  user: ["view"],
};

export const NAMES: Record<string, string> = {
  admin: "Ada Admin",
  BA: "Bea Analyst",
  tester: "Tess Tester",
  user: "Vic Viewer",
};

// The API's default role labels (TZ_ROLE_LABELS can change them).
export const LABELS: Record<string, string> = {
  admin: "Admin",
  BA: "Business analyst",
  tester: "Tester",
  user: "Viewer",
};

export function me(role: string, labels: Record<string, string> = {}): Reply {
  return [
    200,
    {
      id: `u-${role}`,
      email: `${role}@example.com`,
      name: NAMES[role],
      role,
      capabilities: CAPS[role],
      role_labels: { ...LABELS, ...labels },
    },
  ];
}

export function project(
  id: string,
  name: string,
  next_module = "requirements",
  privacy_mask = true,
  status_line = "No document yet",
) {
  return {
    id,
    name,
    description: null,
    base_url: `https://${id}.example.com`,
    created_at: "2026-12-12T09:00:00Z",
    next_module,
    status_line,
    privacy_mask,
  };
}

export const page = (items: unknown[], next_cursor: string | null = null): Reply => [
  200,
  { items, next_cursor },
];

export function renderApp(path: string) {
  window.history.replaceState(null, "", path);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<App queryClient={queryClient} />);
}
