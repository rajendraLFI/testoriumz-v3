// Uploading a requirements document: the file field (shared with New project, step 2), the
// parse job's live progress, and the upload dialog of the Requirements page.
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";

import { errorMessage, success } from "../../api/client";
import {
  acceptedTypesApiDocumentsAcceptedTypesGet,
  uploadDocumentApiProjectsProjectIdDocumentsPost,
} from "../../api/generated/documents/documents";
import { getJobApiJobsJobIdGet } from "../../api/generated/jobs/jobs";
import type { DocumentOut, UploadOut } from "../../api/generated/model";
import { keyIsSpent, useIdempotencyKey } from "../../api/hooks";
import { Button, Feedback } from "../../components/ui";
import { acceptList, fileProblem, fileSize, jobStep } from "./words";

export const ACCEPTED_TYPES_KEY = ["/api/documents/accepted-types"] as const;
export const documentsKey = (projectId: string) => ["/api/projects", projectId, "documents"];

/** The types the server accepts (S-8): the dialog offers exactly these. */
export function useAcceptedTypes() {
  return useQuery({
    queryKey: ACCEPTED_TYPES_KEY,
    queryFn: async () => success(await acceptedTypesApiDocumentsAcceptedTypesGet()),
    staleTime: Infinity,
  });
}

/** A chosen file and, when it cannot be uploaded, why. */
export type Chosen = { file: File; problem: string | null } | null;

export function DocumentFileField({
  chosen,
  onChange,
  optional = false,
}: {
  chosen: Chosen;
  onChange: (chosen: Chosen) => void;
  optional?: boolean;
}) {
  const id = useId();
  const types = useAcceptedTypes();
  const accepted = types.data;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-semibold text-fg">
        Choose a file{optional ? " (optional)" : ""}
      </label>
      <input
        id={id}
        type="file"
        accept={accepted ? acceptList(accepted.types) : undefined}
        disabled={!accepted}
        className="text-sm file:mr-3 file:rounded-sm file:border file:border-line-mid file:bg-card file:px-3 file:py-1.5 file:text-sm file:font-semibold"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (!file || !accepted) return onChange(null);
          onChange({ file, problem: fileProblem(file, accepted.types, accepted.max_bytes) });
        }}
      />
      {accepted ? (
        <p className="text-xs text-fg-faint">
          {accepted.types.map((t) => t.label).join(", ")} · up to {fileSize(accepted.max_bytes)}
        </p>
      ) : types.isError ? (
        <Feedback value={{ kind: "error", text: errorMessage(types.error) }} />
      ) : null}
      {chosen?.problem ? <Feedback value={{ kind: "error", text: chosen.problem }} /> : null}
    </div>
  );
}

export type UploadChoice = "auto" | "new_document" | "new_version";

/** Sends the file to the project. The header is set here: the page may be another one. */
export async function uploadDocument(
  projectId: string,
  file: File,
  choice: UploadChoice,
  documentId: string | null,
  idempotencyKey: string,
): Promise<UploadOut> {
  const response = await uploadDocumentApiProjectsProjectIdDocumentsPost(
    projectId,
    { file, choice, document_id: choice === "new_version" ? documentId : null },
    { headers: { "Idempotency-Key": idempotencyKey, "X-Project-Id": projectId } },
  );
  return success(response) as UploadOut;
}

const FINISHED = new Set(["succeeded", "failed", "cancelled"]);

/** The parse job's live step; asks again every second until the job has finished. */
export function useJob(jobId: string | null, onFinished?: () => void) {
  return useQuery({
    queryKey: ["/api/jobs", jobId],
    queryFn: async () => {
      const job = success(await getJobApiJobsJobIdGet(jobId ?? ""));
      if (FINISHED.has(job.status)) onFinished?.();
      return job;
    },
    enabled: jobId !== null,
    refetchInterval: (query) =>
      query.state.data && FINISHED.has(query.state.data.status) ? false : 1000,
  });
}

export function JobProgress({ jobId, onFinished }: { jobId: string; onFinished?: () => void }) {
  const job = useJob(jobId, onFinished);
  if (!job.data) return <p className="text-sm text-fg-dim">Waiting to start</p>;
  return (
    <p role="status" className="text-sm text-fg-dim">
      {jobStep(job.data)}
    </p>
  );
}

function outcomeText(result: UploadOut): string {
  const where = `${result.document.title}, version ${result.version.number}`;
  if (result.outcome === "duplicate")
    return `This file is already uploaded as ${where}. Nothing new was stored.`;
  return result.outcome === "new_version"
    ? `Uploaded as a new version: ${where}.`
    : `Uploaded as a new document: ${where}.`;
}

export function UploadDialog({
  projectId,
  documents,
  current,
  triggerLabel,
  onUploaded,
}: {
  projectId: string;
  documents: DocumentOut[];
  /** The document on screen: "Upload new version" starts as a new version of it. */
  current?: DocumentOut;
  triggerLabel: string;
  onUploaded?: (result: UploadOut) => void;
}) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<Chosen>(null);
  const startChoice: UploadChoice = current ? "new_version" : "auto";
  const [choice, setChoice] = useState<UploadChoice>(startChoice);
  const [documentId, setDocumentId] = useState(current?.id ?? documents[0]?.id ?? "");
  const [key, renewKey] = useIdempotencyKey();
  const sending = useRef(false);
  const name = useId();

  const upload = useMutation({
    mutationFn: (file: File) => uploadDocument(projectId, file, choice, documentId, key),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: documentsKey(projectId) });
      onUploaded?.(result);
    },
    onSettled: (_data, error) => {
      sending.current = false;
      if (keyIsSpent(error)) renewKey();
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (next) {
      setChosen(null);
      setChoice(startChoice);
      setDocumentId(current?.id ?? documents[0]?.id ?? "");
      upload.reset();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!chosen || chosen.problem || sending.current) return;
    sending.current = true;
    upload.mutate(chosen.file);
  }

  const result = upload.data;
  const refresh = () =>
    void queryClient.invalidateQueries({ queryKey: documentsKey(projectId) });

  return (
    <Dialog.Root open={open} onOpenChange={reset}>
      <Dialog.Trigger asChild>
        <Button variant={current ? "secondary" : "primary"}>{triggerLabel}</Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-brand-ink/30" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-xl bg-card p-6 shadow-lift"
        >
          <Dialog.Title className="text-lg font-semibold">Upload a requirements document</Dialog.Title>
          {result ? (
            <div className="mt-4 flex flex-col gap-3">
              <Feedback value={{ kind: "ok", text: outcomeText(result) }} />
              {result.outcome !== "duplicate" && result.version.job_id ? (
                <JobProgress jobId={result.version.job_id} onFinished={refresh} />
              ) : null}
              <p className="text-xs text-fg-faint">
                You can close this window; reading goes on and the page shows when it is done.
              </p>
              <div className="flex justify-end">
                <Dialog.Close asChild>
                  <Button variant="primary">Close</Button>
                </Dialog.Close>
              </div>
            </div>
          ) : (
            <form className="mt-4 flex flex-col gap-4" onSubmit={submit}>
              <DocumentFileField chosen={chosen} onChange={setChosen} />
              <fieldset className="flex flex-col gap-2 text-sm">
                <legend className="mb-1 font-semibold">File it as</legend>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    name={name}
                    checked={choice === "auto"}
                    onChange={() => setChoice("auto")}
                  />
                  Decide from the file name
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    name={name}
                    checked={choice === "new_document"}
                    onChange={() => setChoice("new_document")}
                  />
                  A new document
                </label>
                {documents.length > 0 ? (
                  <div className="flex items-center gap-2">
                    <label className="flex items-center gap-2">
                      <input
                        type="radio"
                        name={name}
                        checked={choice === "new_version"}
                        onChange={() => setChoice("new_version")}
                      />
                      A new version of
                    </label>
                    <select
                      aria-label="Document"
                      className="rounded-sm border border-line-mid bg-field px-2 py-1"
                      value={documentId}
                      onChange={(e) => {
                        setDocumentId(e.target.value);
                        setChoice("new_version");
                      }}
                    >
                      {documents.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.title}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}
              </fieldset>
              <Feedback
                value={upload.isError ? { kind: "error", text: errorMessage(upload.error) } : null}
              />
              <div className="flex justify-end gap-2">
                <Dialog.Close asChild>
                  <Button>Cancel</Button>
                </Dialog.Close>
                <Button
                  type="submit"
                  variant="primary"
                  disabled={!chosen || chosen.problem !== null || upload.isPending}
                >
                  {upload.isPending ? "Uploading…" : "Upload"}
                </Button>
              </div>
            </form>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
