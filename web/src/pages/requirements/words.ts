// Plain words for what the API reports in codes. The codes are format rules of the API
// (decision 0016); a code not listed here is shown as it is, so nothing is hidden.
import type { FileTypeOut, JobOut, VersionOut } from "../../api/generated/model";

const WARNINGS: Record<string, string> = {
  tracked_changes_accepted:
    "Tracked changes were accepted: the file is read as it would be with all changes kept.",
  tracked_changes_rejected:
    "Tracked changes were rejected: the file is read as it was before the changes.",
  ocr_used: "Some pages are scanned images. Their text was read with OCR and may hold mistakes.",
  ocr_limit_exceeded:
    "The file has too many scanned pages to read with OCR, so their text is missing.",
  parser_text_lost:
    "Not all of the file's text was found in the reading. Compare the reading with the file.",
  no_text: "No text was found in the file.",
  nested_tables_unmatched:
    "Some tables inside tables could not be placed, so their rows may be missing.",
};

export function warningText(code: string): string {
  return WARNINGS[code] ?? code;
}

/** "secret:2" → "2 possible secrets". Reasons carry counts only, never the values. */
export function quarantineReason(reason: string): string {
  const match = /^secret:(\d+)$/.exec(reason);
  if (!match) return reason;
  const count = Number(match[1]);
  return `${count} possible secret${count === 1 ? "" : "s"}`;
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

const PARSE_STATUS: Record<VersionOut["parse_status"], string> = {
  queued: "Waiting",
  parsing: "Reading",
  parsed: "Read",
  requires_review: "Needs a look",
  failed: "Failed",
};

export function parseStatusLabel(status: VersionOut["parse_status"]): string {
  return PARSE_STATUS[status];
}

export function isReading(version: Pick<VersionOut, "parse_status">): boolean {
  return version.parse_status === "queued" || version.parse_status === "parsing";
}

/** What the parse job is doing now, from its progress (`step`, `blocks`). */
export function jobStep(job: Pick<JobOut, "status" | "progress">): string {
  const blocks = typeof job.progress.blocks === "number" ? job.progress.blocks : null;
  if (job.status === "queued") return "Waiting to start";
  if (job.status === "failed" || job.status === "cancelled") return "Reading failed";
  if (job.status === "succeeded" || job.progress.step === "done")
    return blocks === null ? "Read" : `Read: ${blocks} blocks`;
  if (job.progress.step === "saving" && blocks !== null) return `Saving ${blocks} blocks`;
  return "Reading the document";
}

export function acceptList(types: FileTypeOut[]): string {
  return types.flatMap((t) => t.extensions).join(",");
}

/** Why a file cannot be uploaded, before it is sent; `null` when it can. */
export function fileProblem(file: File, types: FileTypeOut[], maxBytes: number): string | null {
  const name = file.name.toLowerCase();
  if (!types.some((t) => t.extensions.some((ext) => name.endsWith(ext))))
    return "Files of this type cannot be read here.";
  if (file.size > maxBytes)
    return `This file is larger than ${fileSize(maxBytes)}, the most that can be uploaded.`;
  return null;
}
