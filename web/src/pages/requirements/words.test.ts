import { describe, expect, it } from "vitest";

import {
  acceptList,
  fileSize,
  jobStep,
  parseStatusLabel,
  quarantineReason,
  warningText,
} from "./words";

describe("plain words for the reading view", () => {
  it("explains each parse warning, and shows an unknown one as it is", () => {
    expect(warningText("ocr_used")).toMatch(/scanned/);
    expect(warningText("ocr_limit_exceeded")).toMatch(/too many/);
    expect(warningText("parser_text_lost")).toMatch(/not all/i);
    expect(warningText("tracked_changes_accepted")).toMatch(/accepted/);
    expect(warningText("something_new")).toBe("something_new");
  });

  it("names quarantine reasons by kind and count, never by value", () => {
    expect(quarantineReason("secret:1")).toBe("1 possible secret");
    expect(quarantineReason("secret:3")).toBe("3 possible secrets");
    expect(quarantineReason("odd")).toBe("odd");
  });

  it("writes sizes people read", () => {
    expect(fileSize(900)).toBe("900 bytes");
    expect(fileSize(2_400)).toBe("2.3 KB");
    expect(fileSize(2_516_582)).toBe("2.4 MB");
  });

  it("labels parse states and job steps", () => {
    expect(parseStatusLabel("requires_review")).toBe("Needs a look");
    expect(jobStep({ status: "queued", progress: {} })).toBe("Waiting to start");
    expect(jobStep({ status: "running", progress: { step: "reading" } })).toBe(
      "Reading the document",
    );
    expect(jobStep({ status: "running", progress: { step: "saving", blocks: 471 } })).toBe(
      "Saving 471 blocks",
    );
    expect(jobStep({ status: "succeeded", progress: { step: "done", blocks: 12 } })).toBe(
      "Read: 12 blocks",
    );
    expect(jobStep({ status: "failed", progress: {} })).toBe("Reading failed");
  });

  it("builds the file picker's accept list from the server's types", () => {
    expect(
      acceptList([
        { key: "pdf", label: "PDF", extensions: [".pdf"], media_type: "application/pdf" },
        { key: "md", label: "Markdown", extensions: [".md", ".markdown"], media_type: "text/markdown" },
      ]),
    ).toBe(".pdf,.md,.markdown");
  });
});
