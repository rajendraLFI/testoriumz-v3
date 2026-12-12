import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type Call, fakeApi, me, page, problem, project, renderApp } from "../../test/fakeApi";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

type Version = ReturnType<typeof version>;

function version(id: string, number: number, extra: Partial<Record<string, unknown>> = {}) {
  return {
    id,
    document_id: "d1",
    number,
    file_name: `Checkout_BRD_v${number}.docx`,
    media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    size: 2_516_582,
    pages: 38,
    parse_status: "parsed",
    review_status: "clear",
    quarantine_reasons: [] as string[],
    warnings: [] as string[],
    job_id: `j${number}`,
    uploaded_by: "u-BA",
    uploaded_by_name: "Bea Analyst",
    created_at: `2026-12-0${number}T10:00:00Z`,
    revision: `rev-${id}`,
    ...extra,
  };
}

function documentOf(latest: Version, versions = latest.number, title = "Checkout BRD") {
  return { id: latest.document_id, title, created_at: "2026-12-01T10:00:00Z", latest, versions };
}

const block = (position: number, kind: string, text: string, page: number | null = 1) => ({
  position,
  kind,
  text,
  page,
  path: [],
  level: kind === "heading" ? 1 : 0,
  start: 0,
  end: text.length,
  flags: [],
});

const TYPES = {
  types: [
    { key: "pdf", label: "PDF document", extensions: [".pdf"], media_type: "application/pdf" },
    { key: "docx", label: "Word document", extensions: [".docx"], media_type: "x" },
    { key: "txt", label: "Plain text", extensions: [".txt"], media_type: "text/plain" },
  ],
  max_bytes: 1000,
};

type Routes = Parameters<typeof fakeApi>[0];

function api(role: string, versions: Version[], extra: Routes = {}) {
  const newest = versions[versions.length - 1];
  return fakeApi({
    "GET /api/me": me(role),
    "GET /api/projects": page([project("p1", "Demo shop")]),
    "GET /api/documents/accepted-types": [200, TYPES],
    "GET /api/projects/p1/documents": page(newest ? [documentOf(newest, versions.length)] : []),
    "GET /api/documents/d1/versions": page(versions),
    "GET /api/document-versions/v2/blocks": page([
      block(0, "heading", "1 Purpose"),
      block(1, "paragraph", "Shoppers pay at checkout."),
      block(2, "heading", "2 Refunds", 2),
      block(3, "table", "Card | 5 days", 2),
    ]),
    "GET /api/document-versions/v1/blocks": page([block(0, "paragraph", "The old text.")]),
    ...extra,
  });
}

const fileInput = () => screen.getByLabelText(/Choose a file/) as HTMLInputElement;
const choose = (file: File) => fireEvent.change(fileInput(), { target: { files: [file] } });
const sentForm = (calls: Call[]) =>
  calls.find((c) => c.method === "POST" && c.path === "/api/projects/p1/documents")
    ?.body as FormData | undefined;

describe("Requirements, step 1: the source document", () => {
  it("offers an upload to a BA when the project has no document", async () => {
    api("BA", []);
    renderApp("/projects/p1/requirements");
    expect(await screen.findByText(/No requirements document yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload document" })).toBeInTheDocument();
  });

  it("shows no upload button to a viewer", async () => {
    api("user", []);
    renderApp("/projects/p1/requirements");
    expect(await screen.findByText(/No requirements document yet/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Upload/ })).toBeNull();
  });

  it("shows the current version's card and every version in the history", async () => {
    api("BA", [version("v1", 1), version("v2", 2)]);
    renderApp("/projects/p1/requirements");
    const card = await screen.findByRole("region", { name: "Source document" });
    expect(within(card).getByText("Checkout_BRD_v2.docx")).toBeInTheDocument();
    expect(within(card).getByText(/Version 2/)).toBeInTheDocument();
    expect(within(card).getByText(/Bea Analyst/)).toBeInTheDocument();
    expect(within(card).getByText(/2.4 MB/)).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Upload new version" })).toBeInTheDocument();

    const history = screen.getByRole("region", { name: "Version history" });
    await within(history).findByText("v1");
    const rows = within(history).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText("v2")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("Current")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("v1")).toBeInTheDocument();
  });

  it("downloads a version with the project header and its own file name", async () => {
    const calls = api("user", [version("v2", 2)], {
      "GET /api/document-versions/v2/file": [200, new Blob(["x"], { type: "text/plain" })],
    });
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }),
    );
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download);
    });
    renderApp("/projects/p1/requirements");
    const card = await screen.findByRole("region", { name: "Source document" });
    fireEvent.click(within(card).getByRole("button", { name: "Download" }));
    await waitFor(() => expect(saved).toEqual(["Checkout_BRD_v2.docx"]));
    const call = calls.find((c) => c.path === "/api/document-versions/v2/file");
    expect(call?.headers.get("X-Project-Id")).toBe("p1");
  });
});

describe("Requirements, the reading view", () => {
  it("shows headings, blocks by page, and the warnings in plain words", async () => {
    api("user", [version("v2", 2, { warnings: ["tracked_changes_accepted", "ocr_used"] })]);
    renderApp("/projects/p1/requirements");
    const reading = await screen.findByRole("region", { name: /What was read/ });
    const outline = await within(reading).findByRole("navigation", { name: "Headings" });
    expect(within(outline).getByText("1 Purpose")).toBeInTheDocument();
    expect(within(outline).getByText("2 Refunds")).toBeInTheDocument();
    expect(within(reading).getByText("Shoppers pay at checkout.")).toBeInTheDocument();
    expect(within(reading).getByText("Card | 5 days")).toBeInTheDocument();
    expect(within(reading).getByText("Page 2")).toBeInTheDocument();
    expect(within(reading).getByText(/Tracked changes were accepted/)).toBeInTheDocument();
    expect(within(reading).getByText(/scanned/)).toBeInTheDocument();
  });

  it("reads an older version when its row is chosen", async () => {
    api("user", [version("v1", 1), version("v2", 2)]);
    renderApp("/projects/p1/requirements");
    const history = await screen.findByRole("region", { name: "Version history" });
    fireEvent.click(await within(history).findByRole("button", { name: "Read v1" }));
    expect(await screen.findByText("The old text.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /What was read in v1/ })).toBeInTheDocument();
  });

  it("loads more blocks on request", async () => {
    const calls = api("user", [version("v2", 2)], {
      "GET /api/document-versions/v2/blocks": (call) =>
        call.query.get("cursor") === "next"
          ? page([block(1, "paragraph", "The second page of blocks.")])
          : page([block(0, "paragraph", "The first page of blocks.")], "next"),
    });
    renderApp("/projects/p1/requirements");
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText("The second page of blocks.")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith("/blocks")).length).toBe(2);
  });

  it("shows live progress while the version is being read", async () => {
    api("user", [version("v2", 2, { parse_status: "parsing" })], {
      "GET /api/jobs/j2": [
        200,
        {
          id: "j2",
          kind: "documents.parse",
          status: "running",
          progress: { step: "reading" },
          warnings: [],
          error: null,
          created_at: "2026-12-12T09:00:00Z",
          started_at: null,
          finished_at: null,
        },
      ],
    });
    renderApp("/projects/p1/requirements");
    expect(await screen.findByText("Reading the document")).toBeInTheDocument();
  });

  it("says when reading failed", async () => {
    api("user", [version("v2", 2, { parse_status: "failed" })]);
    renderApp("/projects/p1/requirements");
    expect(await screen.findByText(/could not be read/)).toBeInTheDocument();
  });
});

describe("Requirements, quarantine", () => {
  const held = () => version("v2", 2, { review_status: "quarantined", quarantine_reasons: ["secret:2"] });

  it("lets a BA release a quarantined version, with its revision", async () => {
    const calls = api("BA", [held()], {
      "POST /api/document-versions/v2/release": [200, { ...held(), review_status: "released" }],
    });
    renderApp("/projects/p1/requirements");
    const banner = await screen.findByRole("alert", { name: "Quarantined" });
    expect(within(banner).getByText(/2 possible secrets/)).toBeInTheDocument();
    fireEvent.click(within(banner).getByRole("button", { name: "Release" }));
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/document-versions/v2/release")).toBe(true),
    );
    const call = calls.find((c) => c.path === "/api/document-versions/v2/release");
    expect(call?.headers.get("If-Match")).toBe("rev-v2");
  });

  it("lets a BA reject it", async () => {
    const calls = api("BA", [held()], {
      "POST /api/document-versions/v2/reject": [200, { ...held(), review_status: "rejected" }],
    });
    renderApp("/projects/p1/requirements");
    const banner = await screen.findByRole("alert", { name: "Quarantined" });
    fireEvent.click(within(banner).getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/document-versions/v2/reject")).toBe(true),
    );
  });

  it("shows the refusal when someone else changed it first", async () => {
    api("BA", [held()], {
      "POST /api/document-versions/v2/release": problem(
        412,
        "stale_revision",
        "Someone else changed this version. Reload and try again.",
      ),
    });
    renderApp("/projects/p1/requirements");
    const banner = await screen.findByRole("alert", { name: "Quarantined" });
    fireEvent.click(within(banner).getByRole("button", { name: "Release" }));
    expect(await screen.findByText(/Someone else changed this version/)).toBeInTheDocument();
  });

  it("shows the banner without buttons to a viewer", async () => {
    api("user", [held()]);
    renderApp("/projects/p1/requirements");
    const banner = await screen.findByRole("alert", { name: "Quarantined" });
    expect(within(banner).queryByRole("button")).toBeNull();
  });

  it("marks a rejected version", async () => {
    api("user", [version("v2", 2, { review_status: "rejected", quarantine_reasons: ["secret:1"] })]);
    renderApp("/projects/p1/requirements");
    expect(await screen.findByText(/Rejected/)).toBeInTheDocument();
  });
});

describe("The upload dialog", () => {
  const uploaded = (outcome: string, v = version("v3", 3, { parse_status: "queued" })) => [
    201,
    { outcome, document: documentOf(v, 3), version: v },
  ] as [number, unknown];

  async function openDialog(name = "Upload document") {
    fireEvent.click(await screen.findByRole("button", { name }));
    return screen.findByRole("dialog", { name: /Upload/ });
  }

  it("lists the types the server accepts", async () => {
    api("BA", []);
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog();
    expect(await within(dialog).findByText(/PDF document, Word document, Plain text/)).toBeInTheDocument();
    expect(fileInput().accept).toBe(".pdf,.docx,.txt");
  });

  it("refuses a file that is too large before sending it", async () => {
    const calls = api("BA", []);
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog();
    await within(dialog).findByText(/PDF document/);
    choose(new File(["x".repeat(1001)], "big.pdf", { type: "application/pdf" }));
    expect(await within(dialog).findByText(/larger than/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Upload" })).toBeDisabled();
    expect(sentForm(calls)).toBeUndefined();
  });

  it("refuses a type the server does not accept", async () => {
    api("BA", []);
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog();
    await within(dialog).findByText(/PDF document/);
    choose(new File(["MZ"], "setup.exe"));
    expect(await within(dialog).findByText(/cannot be read/)).toBeInTheDocument();
  });

  it("uploads, lets the server decide by default, and shows the reading progress", async () => {
    const calls = api("BA", [], {
      "POST /api/projects/p1/documents": uploaded("new_document"),
      "GET /api/jobs/j3": [
        200,
        {
          id: "j3",
          kind: "documents.parse",
          status: "running",
          progress: { step: "saving", blocks: 40 },
          warnings: [],
          error: null,
          created_at: "2026-12-12T09:00:00Z",
          started_at: null,
          finished_at: null,
        },
      ],
    });
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog();
    await within(dialog).findByText(/PDF document/);
    choose(new File(["hello"], "notes.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByText(/Saving 40 blocks/)).toBeInTheDocument();
    const form = sentForm(calls)!;
    expect((form.get("file") as File).name).toBe("notes.txt");
    expect(form.get("choice")).toBe("auto");
    expect(form.get("document_id")).toBeNull();
    const call = calls.find((c) => c.method === "POST");
    expect(call?.headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("files a new version under the chosen document", async () => {
    const calls = api("BA", [version("v2", 2)], {
      "POST /api/projects/p1/documents": uploaded("new_version"),
    });
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog("Upload new version");
    await within(dialog).findByText(/PDF document/);
    expect(within(dialog).getByRole("radio", { name: /A new version of/ })).toBeChecked();
    choose(new File(["hello"], "other name.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    await waitFor(() => expect(sentForm(calls)).toBeDefined());
    expect(sentForm(calls)!.get("choice")).toBe("new_version");
    expect(sentForm(calls)!.get("document_id")).toBe("d1");
  });

  it("can file it as a new document instead", async () => {
    const calls = api("BA", [version("v2", 2)], {
      "POST /api/projects/p1/documents": uploaded("new_document"),
    });
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog("Upload new version");
    await within(dialog).findByText(/PDF document/);
    fireEvent.click(within(dialog).getByRole("radio", { name: "A new document" }));
    choose(new File(["hello"], "x.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    await waitFor(() => expect(sentForm(calls)).toBeDefined());
    expect(sentForm(calls)!.get("choice")).toBe("new_document");
    expect(sentForm(calls)!.get("document_id")).toBeNull();
  });

  it("says when the file is already uploaded", async () => {
    const v2 = version("v2", 2);
    api("BA", [v2], {
      "POST /api/projects/p1/documents": [200, { outcome: "duplicate", document: documentOf(v2), version: v2 }],
    });
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog("Upload new version");
    await within(dialog).findByText(/PDF document/);
    choose(new File(["hello"], "again.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(
      await within(dialog).findByText(/already uploaded as Checkout BRD, version 2/),
    ).toBeInTheDocument();
  });

  it("shows the server's refusal", async () => {
    api("BA", [], {
      "POST /api/projects/p1/documents": problem(415, "unsupported_type", "This type of file cannot be read."),
    });
    renderApp("/projects/p1/requirements");
    const dialog = await openDialog();
    await within(dialog).findByText(/PDF document/);
    choose(new File(["hello"], "x.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/cannot be read/);
  });
});

describe("New project, step 2: the requirements document", () => {
  it("creates the project, uploads the file to it, and opens Requirements", async () => {
    const created = project("p2", "Card shop");
    const v = version("v1", 1, { parse_status: "queued" });
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/projects": page([project("p1", "Demo shop")]),
      "GET /api/documents/accepted-types": [200, TYPES],
      "POST /api/projects": [201, created],
      "POST /api/projects/p2/documents": [201, { outcome: "new_document", document: documentOf(v), version: v }],
    });
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "New project" }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    fireEvent.change(within(dialog).getByLabelText("Project name"), { target: { value: "Card shop" } });
    await within(dialog).findByText(/PDF document/);
    choose(new File(["hello"], "brd.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(window.location.pathname).toBe("/projects/p2/requirements"));
    const upload = calls.find((c) => c.path === "/api/projects/p2/documents");
    expect(upload?.headers.get("X-Project-Id")).toBe("p2");
    expect(((upload?.body as FormData).get("file") as File).name).toBe("brd.txt");
  });

  it("keeps the project when the upload is refused, and says so", async () => {
    fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/projects": page([]),
      "GET /api/documents/accepted-types": [200, TYPES],
      "POST /api/projects": [201, project("p2", "Card shop")],
      "POST /api/projects/p2/documents": problem(415, "unsupported_type", "This type of file cannot be read."),
    });
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "New project" }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    fireEvent.change(within(dialog).getByLabelText("Project name"), { target: { value: "Card shop" } });
    await within(dialog).findByText(/PDF document/);
    choose(new File(["hello"], "brd.txt", { type: "text/plain" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      /project was created, but the document was not uploaded/,
    );
    expect(within(dialog).getByRole("button", { name: "Open the project" })).toBeInTheDocument();
  });

  it("still creates a project without a document", async () => {
    const calls = fakeApi({
      "GET /api/me": me("admin"),
      "GET /api/projects": page([]),
      "GET /api/documents/accepted-types": [200, TYPES],
      "POST /api/projects": [201, project("p2", "Card shop")],
    });
    renderApp("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "New project" }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    fireEvent.change(within(dialog).getByLabelText("Project name"), { target: { value: "Card shop" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(window.location.pathname).toBe("/projects/p2"));
    expect(calls.some((c) => c.path.endsWith("/documents"))).toBe(false);
  });
});
