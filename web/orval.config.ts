import { defineConfig } from "orval";

// Hooks generated from the backend's OpenAPI. Regenerate with `pnpm --filter @tz/web api:gen`.
// The fetch client is used, so no axios (decision 0001).
export default defineConfig({
  testoriumz: {
    input: "../backend/openapi.json",
    output: {
      mode: "tags-split",
      target: "src/api/generated",
      schemas: "src/api/generated/model",
      client: "react-query",
      httpClient: "fetch",
      clean: true,
      override: {
        mutator: { path: "src/api/client.ts", name: "apiFetch" },
      },
    },
  },
});
