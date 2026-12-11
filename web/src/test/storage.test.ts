import { describe, expect, it } from "vitest";

// Node 22+ has its own `localStorage` global, which can hide jsdom's real one.
describe("localStorage in tests", () => {
  it("writes and reads", () => {
    window.localStorage.setItem("tz-test", "1");
    expect(window.localStorage.getItem("tz-test")).toBe("1");
    window.localStorage.removeItem("tz-test");
    expect(window.localStorage.getItem("tz-test")).toBeNull();
    expect(globalThis.localStorage).toBe(window.localStorage);
  });
});
