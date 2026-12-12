// Every API call goes through `apiFetch`: the generated hooks use it as their fetch
// (orval `mutator`, see orval.config.ts).
// - Cookies are sent (`credentials: "include"`); the session cookie is HttpOnly.
// - Writes carry `X-Requested-With: tp`, the CSRF guard the API checks.
// - On a project page (`/projects/:id/...`) calls carry `X-Project-Id`.
// - A problem-details answer is thrown as an `ApiError`; a 401 also tells the sign-in
//   handler (AuthProvider), which sends the user to /sign-in.

export type Problem = {
  status: number;
  code: string;
  detail: string;
  details: Record<string, unknown>;
};

export class ApiError extends Error implements Problem {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly details: Record<string, unknown>;

  constructor(problem: Problem) {
    super(problem.detail);
    this.name = "ApiError";
    this.status = problem.status;
    this.code = problem.code;
    this.detail = problem.detail;
    this.details = problem.details;
  }
}

const READS = new Set(["GET", "HEAD", "OPTIONS"]);

let unauthorized: (() => void) | null = null;

/** The AuthProvider registers what happens on a 401; `null` removes it. */
export function onUnauthorized(handler: (() => void) | null): void {
  unauthorized = handler;
}

export function projectIdFromPath(path: string): string | null {
  const match = /^\/projects\/([^/]+)/.exec(path);
  return match?.[1] ? decodeURIComponent(match[1]) : null;
}

async function readBody(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

function toProblem(status: number, body: unknown): Problem {
  const value = (typeof body === "object" && body !== null ? body : {}) as Partial<Problem>;
  // nginx refuses a body over its limit with its own page, before the API sees it.
  if (status === 413 && typeof value.code !== "string")
    return { status, code: "too_large", detail: "The file is too large to upload.", details: {} };
  return {
    status,
    code: typeof value.code === "string" ? value.code : "http_error",
    detail: typeof value.detail === "string" ? value.detail : "Something went wrong",
    details: typeof value.details === "object" && value.details !== null ? value.details : {},
  };
}

async function send(url: string, options: RequestInit): Promise<Response> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (!READS.has(method)) headers.set("X-Requested-With", "tp");
  const projectId = projectIdFromPath(window.location.pathname);
  if (projectId !== null && !headers.has("X-Project-Id")) headers.set("X-Project-Id", projectId);
  try {
    return await fetch(url, { ...options, method, headers, credentials: "include" });
  } catch {
    throw new ApiError({
      status: 0,
      code: "network_error",
      detail: "The server cannot be reached. Check your connection and try again.",
      details: {},
    });
  }
}

export const apiFetch = async <T>(url: string, options: RequestInit = {}): Promise<T> => {
  const res = await send(url, options);
  const data = await readBody(res);
  if (!res.ok) {
    if (res.status === 401) unauthorized?.();
    throw new ApiError(toProblem(res.status, data));
  }
  return { data, status: res.status, headers: res.headers } as T;
};

/**
 * Saves a file the API serves, under `fileName`. A plain link cannot carry the project
 * header the API needs, so the file is fetched and handed to the browser as a download.
 */
export async function downloadFile(url: string, fileName: string): Promise<void> {
  const res = await send(url, { method: "GET" });
  if (!res.ok) {
    if (res.status === 401) unauthorized?.();
    throw new ApiError(toProblem(res.status, await readBody(res)));
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await res.blob());
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(link.href);
}

/** A message for people: the problem's detail, or a plain fallback. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  return "Something went wrong. Try again.";
}

/** The body of a successful answer. Error answers never get here: `apiFetch` throws them. */
export function success<R extends { status: number; data: unknown }>(
  response: R,
): Exclude<R, { status: 422 }>["data"] {
  return response.data as Exclude<R, { status: 422 }>["data"];
}
