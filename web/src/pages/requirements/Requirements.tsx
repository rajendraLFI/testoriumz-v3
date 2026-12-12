// Requirements, step 1 (mockup requirements.html): the source document, its versions, and
// what was read out of it. Use cases and criteria (the later steps) arrive in V3b.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { downloadFile, errorMessage, success } from "../../api/client";
import {
  getDownloadFileApiDocumentVersionsVersionIdFileGetUrl,
  listBlocksApiDocumentVersionsVersionIdBlocksGet,
  listDocumentsApiProjectsProjectIdDocumentsGet,
  listVersionsApiDocumentsDocumentIdVersionsGet,
  rejectVersionApiDocumentVersionsVersionIdRejectPost,
  releaseVersionApiDocumentVersionsVersionIdReleasePost,
} from "../../api/generated/documents/documents";
import type { BlockOut, DocumentOut, ProjectOut, VersionOut } from "../../api/generated/model";
import { usePagedList } from "../../api/hooks";
import { RequireCapability } from "../../components/RequireCapability";
import { Button, Card, Chip, Feedback, type FeedbackValue, PageHeader } from "../../components/ui";
import { documentsKey, JobProgress, UploadDialog } from "./upload";
import {
  day,
  fileSize,
  isReading,
  parseStatusLabel,
  quarantineReason,
  warningText,
} from "./words";

const BLOCKS_PER_PAGE = 200;

/** The document whose newest version was uploaded last. */
function newestDocument(documents: DocumentOut[]): DocumentOut | undefined {
  return [...documents].sort((a, b) => b.latest.created_at.localeCompare(a.latest.created_at))[0];
}

export function Requirements({ project }: { project: ProjectOut }) {
  const projectId = project.id;
  const [documentId, setDocumentId] = useState<string | null>(null);
  const [versionId, setVersionId] = useState<string | null>(null);
  const [note, setNote] = useState<FeedbackValue>(null);

  const documents = useQuery({
    queryKey: documentsKey(projectId),
    queryFn: async () =>
      success(await listDocumentsApiProjectsProjectIdDocumentsGet(projectId, { limit: 100 })),
  });
  const items = documents.data?.items ?? [];
  const current = items.find((d) => d.id === documentId) ?? newestDocument(items);

  const upload = (
    <RequireCapability capability="manage_requirements">
      <UploadDialog
        projectId={projectId}
        documents={items}
        triggerLabel="Upload document"
        onUploaded={(result) => {
          setDocumentId(result.document.id);
          setVersionId(null);
        }}
      />
    </RequireCapability>
  );

  return (
    <>
      <PageHeader
        title="Requirements"
        subtitle="Step 1: the source document. Use cases and acceptance criteria arrive in stage V3b."
        actions={upload}
      />
      <div className="flex flex-col gap-4">
        {documents.isPending ? <p className="text-fg-dim">Loading…</p> : null}
        {documents.isError ? (
          <Feedback value={{ kind: "error", text: errorMessage(documents.error) }} />
        ) : null}
        <Feedback value={note} />
        {documents.isSuccess && !current ? (
          <Card>
            <h2 className="font-semibold">No requirements document yet</h2>
            <p className="mt-1 text-sm text-fg-dim">
              Requirements, use cases and acceptance criteria are read out of a document such as
              a BRD or PRD. A business analyst or admin uploads it.
            </p>
          </Card>
        ) : null}
        {current ? (
          <DocumentView
            key={current.id}
            projectId={projectId}
            documents={items}
            current={current}
            versionId={versionId}
            onDocument={(id) => {
              setDocumentId(id);
              setVersionId(null);
            }}
            onVersion={setVersionId}
            onNote={setNote}
          />
        ) : null}
      </div>
    </>
  );
}

function DocumentView({
  projectId,
  documents,
  current,
  versionId,
  onDocument,
  onVersion,
  onNote,
}: {
  projectId: string;
  documents: DocumentOut[];
  current: DocumentOut;
  versionId: string | null;
  onDocument: (id: string) => void;
  onVersion: (id: string) => void;
  onNote: (note: FeedbackValue) => void;
}) {
  const versions = useQuery({
    queryKey: [...documentsKey(projectId), current.id, "versions"],
    queryFn: async () =>
      success(await listVersionsApiDocumentsDocumentIdVersionsGet(current.id, { limit: 100 })),
  });
  const list = versions.data?.items ?? [current.latest];
  const newest = list[list.length - 1] ?? current.latest;
  const shown = list.find((v) => v.id === versionId) ?? newest;

  async function download(version: VersionOut) {
    onNote(null);
    try {
      await downloadFile(
        getDownloadFileApiDocumentVersionsVersionIdFileGetUrl(version.id),
        version.file_name,
      );
    } catch (error) {
      onNote({ kind: "error", text: errorMessage(error) });
    }
  }

  return (
    <>
      <Card label="Source document">
        <header className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-semibold">Source document</h2>
            <p className="text-sm text-fg-dim">
              Everything later is read out of this file, and traced back to it.
            </p>
          </div>
          {documents.length > 1 ? (
            <select
              aria-label="Showing document"
              className="rounded-sm border border-line-mid bg-field px-2 py-1 text-sm"
              value={current.id}
              onChange={(e) => onDocument(e.target.value)}
            >
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </select>
          ) : null}
        </header>
        <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="truncate font-semibold">{newest.file_name}</p>
            <p className="text-sm text-fg-dim">
              Version {newest.number} · uploaded {day(newest.created_at)}
              {newest.uploaded_by_name ? ` by ${newest.uploaded_by_name}` : ""}
            </p>
            <dl className="mt-3 grid grid-cols-[6rem_1fr] gap-y-1 text-sm">
              <dt className="text-fg-dim">Document</dt>
              <dd>{current.title}</dd>
              <dt className="text-fg-dim">Size</dt>
              <dd>
                {fileSize(newest.size)}
                {newest.pages ? ` · ${newest.pages} pages` : ""}
              </dd>
              <dt className="text-fg-dim">Reading</dt>
              <dd>{parseStatusLabel(newest.parse_status)}</dd>
            </dl>
          </div>
          <div className="flex gap-2">
            <Button onClick={() => void download(newest)}>Download</Button>
            <RequireCapability capability="manage_requirements">
              <UploadDialog
                projectId={projectId}
                documents={documents}
                current={current}
                triggerLabel="Upload new version"
                onUploaded={() => onVersion("")}
              />
            </RequireCapability>
          </div>
        </div>
      </Card>

      <Card label="Version history">
        <h2 className="font-semibold">Version history</h2>
        <p className="text-sm text-fg-dim">
          Each upload is kept, so later work can always name the version it came from.
        </p>
        {versions.isPending ? <p className="mt-3 text-sm text-fg-dim">Loading…</p> : null}
        {versions.isError ? (
          <Feedback value={{ kind: "error", text: errorMessage(versions.error) }} />
        ) : null}
        <ul hidden={!versions.isSuccess} className="mt-3 divide-y divide-line">
          {[...list].reverse().map((v) => (
            <li key={v.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
              <span className="w-10 font-semibold">v{v.number}</span>
              <span className="min-w-0 flex-1 truncate">
                {v.file_name}
                {v.pages ? ` · ${v.pages} pages` : ""} · {day(v.created_at)}
              </span>
              {v.id === newest.id ? <Chip>Current</Chip> : null}
              {v.review_status === "quarantined" ? <Chip tone="warn">Quarantined</Chip> : null}
              <Button
                variant="ghost"
                aria-label={`Read v${v.number}`}
                aria-pressed={v.id === shown.id}
                onClick={() => onVersion(v.id)}
              >
                Read
              </Button>
              <Button
                variant="ghost"
                aria-label={`Download v${v.number}`}
                onClick={() => void download(v)}
              >
                Download
              </Button>
            </li>
          ))}
        </ul>
      </Card>

      <ReadingView projectId={projectId} version={shown} />
    </>
  );
}

function ReadingView({ projectId, version }: { projectId: string; version: VersionOut }) {
  const queryClient = useQueryClient();
  const readable = version.parse_status === "parsed" || version.parse_status === "requires_review";
  const blocks = usePagedList(
    [...documentsKey(projectId), "blocks", version.id],
    async (cursor) =>
      success(
        await listBlocksApiDocumentVersionsVersionIdBlocksGet(version.id, {
          cursor,
          limit: BLOCKS_PER_PAGE,
        }),
      ),
    readable,
  );
  const refresh = () => void queryClient.invalidateQueries({ queryKey: documentsKey(projectId) });

  return (
    <Card label={`What was read in v${version.number}`}>
      <h2 className="font-semibold">What was read in v{version.number}</h2>
      <div className="mt-3 flex flex-col gap-3">
        <QuarantineBanner projectId={projectId} version={version} />
        {isReading(version) ? (
          version.job_id ? (
            <JobProgress jobId={version.job_id} onFinished={refresh} />
          ) : (
            <p className="text-sm text-fg-dim">Waiting to start</p>
          )
        ) : null}
        {version.parse_status === "failed" ? (
          <Feedback
            value={{
              kind: "error",
              text: "This version could not be read. Upload the file again, or another copy of it.",
            }}
          />
        ) : null}
        {version.warnings.length > 0 ? (
          <ul className="flex list-disc flex-col gap-1 rounded-sm bg-warn/10 py-2 pl-8 pr-3 text-sm">
            {version.warnings.map((code) => (
              <li key={code}>{warningText(code)}</li>
            ))}
          </ul>
        ) : null}
        {blocks.isError ? (
          <Feedback value={{ kind: "error", text: errorMessage(blocks.error) }} />
        ) : null}
        {readable && blocks.items.length > 0 ? (
          <div className="grid gap-6 md:grid-cols-[14rem_1fr]">
            <Outline blocks={blocks.items} />
            <Blocks blocks={blocks.items} />
          </div>
        ) : null}
        {blocks.hasNextPage ? (
          <div>
            <Button
              onClick={() => void blocks.fetchNextPage()}
              disabled={blocks.isFetchingNextPage}
            >
              Show more
            </Button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

const blockId = (block: BlockOut) => `block-${block.position}`;

function Outline({ blocks }: { blocks: BlockOut[] }) {
  const headings = blocks.filter((b) => b.kind === "heading");
  if (headings.length === 0) return <div />;
  return (
    <nav aria-label="Headings" className="text-sm md:sticky md:top-4 md:self-start">
      <ul className="flex flex-col gap-1">
        {headings.map((h) => (
          <li key={h.position} style={{ paddingLeft: `${Math.max(0, h.level - 1) * 0.75}rem` }}>
            <a href={`#${blockId(h)}`} className="text-fg-dim hover:text-accent-ink">
              {h.text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

const KIND_LOOK: Record<BlockOut["kind"], string> = {
  heading: "font-semibold text-fg",
  paragraph: "",
  list_item: "pl-4 before:-ml-3 before:mr-1 before:content-['•']",
  table: "rounded-sm bg-sunk px-2 py-1 font-mono text-xs",
  cell: "rounded-sm bg-sunk px-2 py-1 font-mono text-xs",
  image: "italic text-fg-dim",
};

function Blocks({ blocks }: { blocks: BlockOut[] }) {
  return (
    <div className="flex min-w-0 flex-col gap-2 text-sm">
      {blocks.map((block, index) => {
        const previous = blocks[index - 1];
        const newPage = block.page !== null && block.page !== previous?.page;
        return (
          <div key={block.position}>
            {newPage ? (
              <p className="mb-2 mt-2 text-2xs font-semibold uppercase text-fg-faint">
                Page {block.page}
              </p>
            ) : null}
            <p id={blockId(block)} className={`whitespace-pre-wrap ${KIND_LOOK[block.kind]}`}>
              {block.text}
            </p>
          </div>
        );
      })}
    </div>
  );
}

function QuarantineBanner({ projectId, version }: { projectId: string; version: VersionOut }) {
  const queryClient = useQueryClient();
  const review = useMutation({
    mutationFn: async (action: "release" | "reject") => {
      const send =
        action === "release"
          ? releaseVersionApiDocumentVersionsVersionIdReleasePost
          : rejectVersionApiDocumentVersionsVersionIdRejectPost;
      return success(await send(version.id, { headers: { "If-Match": version.revision } }));
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: documentsKey(projectId) }),
  });
  const reasons = version.quarantine_reasons.map(quarantineReason).join(", ");

  if (version.review_status === "rejected")
    return (
      <p className="rounded-sm bg-bad/10 px-3 py-2 text-sm text-bad">
        Rejected: this version holds {reasons || "something that must not be read"}. No AI step
        reads it.
      </p>
    );
  if (version.review_status === "released")
    return (
      <p className="rounded-sm bg-sunk px-3 py-2 text-sm text-fg-dim">
        Released after quarantine ({reasons}): a person decided it may be read.
      </p>
    );
  if (version.review_status !== "quarantined") return null;
  return (
    <>
      <div
        role="alert"
        aria-label="Quarantined"
        className="flex flex-wrap items-center justify-between gap-3 rounded-sm bg-warn/10 px-3 py-2 text-sm"
      >
        <p>
          <strong>Quarantined:</strong> this version holds {reasons}. No AI step reads it until a
          person releases it.
        </p>
        <RequireCapability capability="manage_requirements">
          <div className="flex gap-2">
            <Button disabled={review.isPending} onClick={() => review.mutate("release")}>
              Release
            </Button>
            <Button
              variant="danger"
              disabled={review.isPending}
              onClick={() => review.mutate("reject")}
            >
              Reject
            </Button>
          </div>
        </RequireCapability>
      </div>
      <Feedback
        value={review.isError ? { kind: "error", text: errorMessage(review.error) } : null}
      />
    </>
  );
}
