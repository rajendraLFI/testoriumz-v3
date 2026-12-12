import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./client";
import { keyIsSpent, newIdempotencyKey } from "./hooks";

afterEach(() => vi.unstubAllGlobals());

describe("newIdempotencyKey", () => {
  it("makes a fresh UUID each time", () => {
    const a = newIdempotencyKey();
    expect(a).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(newIdempotencyKey()).not.toBe(a);
  });

  it("works on a plain-http page, where crypto.randomUUID is missing", () => {
    vi.stubGlobal("crypto", { getRandomValues: crypto.getRandomValues.bind(crypto) });
    expect(newIdempotencyKey()).toMatch(/^[0-9a-f-]{36}$/);
  });
});

describe("keyIsSpent", () => {
  const problem = (status: number) => new ApiError({ status, code: "x", detail: "x", details: {} });

  it("is spent once the server answered, success or not", () => {
    expect(keyIsSpent(null)).toBe(true);
    expect(keyIsSpent(problem(404))).toBe(true);
    expect(keyIsSpent(problem(422))).toBe(true);
  });

  it("is kept when no answer came, so the retry is not applied twice", () => {
    expect(keyIsSpent(problem(0))).toBe(false);
  });
});
