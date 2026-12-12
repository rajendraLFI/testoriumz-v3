import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, downloadFile, onUnauthorized, projectIdFromPath } from "./client";

type Call = { url: string; init: RequestInit };
let calls: Call[];

function answer(status: number, body?: unknown, contentType = "application/json") {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      return new Response(body === undefined ? null : JSON.stringify(body), {
        status,
        headers: { "content-type": contentType },
      });
    }),
  );
}

const sent = () => new Headers(calls[0]?.init.headers);

beforeEach(() => {
  calls = [];
  window.history.replaceState(null, "", "/projects");
});
afterEach(() => {
  vi.unstubAllGlobals();
  onUnauthorized(null);
});

describe("apiFetch", () => {
  it("sends cookies and no CSRF header on a GET", async () => {
    answer(200, { items: [] });
    const result = await apiFetch<{ data: unknown; status: number }>("/api/projects", {
      method: "GET",
    });
    expect(result.status).toBe(200);
    expect(result.data).toEqual({ items: [] });
    expect(calls[0]?.init.credentials).toBe("include");
    expect(sent().has("X-Requested-With")).toBe(false);
  });

  it("adds the CSRF header to every write and keeps the caller's headers", async () => {
    answer(201, { id: "e1" });
    await apiFetch("/api/x", { method: "POST", headers: { "Idempotency-Key": "k1" } });
    expect(sent().get("X-Requested-With")).toBe("tp");
    expect(sent().get("Idempotency-Key")).toBe("k1");
  });

  it("adds X-Project-Id on project pages only", async () => {
    answer(200, {});
    window.history.replaceState(null, "", "/projects/abc-1/test-lab");
    await apiFetch("/api/x", { method: "GET" });
    expect(sent().get("X-Project-Id")).toBe("abc-1");

    calls = [];
    window.history.replaceState(null, "", "/projects");
    await apiFetch("/api/x", { method: "GET" });
    expect(sent().has("X-Project-Id")).toBe(false);
  });

  it("gives an empty answer as undefined data", async () => {
    answer(204);
    const result = await apiFetch<{ data: unknown; status: number }>("/api/auth/logout", {
      method: "POST",
    });
    expect(result).toMatchObject({ status: 204, data: undefined });
  });

  it("throws problem details as an ApiError", async () => {
    answer(
      409,
      {
        type: "urn:testoriumz:problem:version_changed",
        title: "Conflict",
        status: 409,
        detail: "This item changed since you loaded it.",
        code: "version_changed",
        details: {},
      },
      "application/problem+json",
    );
    const error = await apiFetch("/api/x", { method: "PATCH" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "version_changed" });
    expect((error as ApiError).message).toBe("This item changed since you loaded it.");
  });

  it("tells the sign-in handler about a 401", async () => {
    answer(401, { status: 401, code: "not_signed_in", detail: "Sign in first", details: {} });
    const handler = vi.fn();
    onUnauthorized(handler);
    await expect(apiFetch("/api/projects", { method: "GET" })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledOnce();
  });

  it("turns a network failure into an ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    await expect(apiFetch("/api/x", { method: "GET" })).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
  });
});

describe("projectIdFromPath", () => {
  it("reads the project id from a project page", () => {
    expect(projectIdFromPath("/projects/p1")).toBe("p1");
    expect(projectIdFromPath("/projects/p1/defects")).toBe("p1");
    expect(projectIdFromPath("/projects")).toBeNull();
    expect(projectIdFromPath("/admin/users")).toBeNull();
  });
});

describe("a refusal that is not problem details", () => {
  it("names a file that is too large, when nginx answers 413 with its own page", async () => {
    answer(413, undefined, "text/html");
    const error = await apiFetch("/api/projects/p1/documents", { method: "POST" }).catch(
      (e: unknown) => e,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("too_large");
    expect((error as ApiError).detail).toMatch(/too large/);
  });
});

describe("downloadFile", () => {
  it("fetches with the project header and saves the file under its name", async () => {
    window.history.replaceState(null, "", "/projects/p1/requirements");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit) => {
        calls.push({ url, init });
        return new Response(new Blob(["abc"], { type: "text/plain" }), { status: 200 });
      }),
    );
    const created = vi.fn(() => "blob:x");
    const revoked = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const clicked: string[] = [];
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        clicked.push(this.download);
      });

    await downloadFile("/api/document-versions/v1/file", "brs.docx");

    expect(calls[0]?.url).toBe("/api/document-versions/v1/file");
    expect(sent().get("X-Project-Id")).toBe("p1");
    expect(calls[0]?.init.credentials).toBe("include");
    expect(clicked).toEqual(["brs.docx"]);
    expect(revoked).toHaveBeenCalledWith("blob:x");
    click.mockRestore();
  });

  it("throws the problem when the server refuses", async () => {
    answer(404, { code: "not_found", detail: "No such version", details: {} });
    await expect(downloadFile("/api/document-versions/v9/file", "x")).rejects.toMatchObject({
      code: "not_found",
    });
  });
});
