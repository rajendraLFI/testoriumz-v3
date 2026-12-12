# How to write the answer sheet for the scorecard

The scorecard (decision 0002) checks how well TestoriumZ reads a business document. It
compares what TestoriumZ found with an **answer sheet** that a person wrote by hand. This
guide is for the BA or tester who writes that answer sheet.

## The rules

- **A person writes it, never the AI.** If the AI wrote the answer, the scorecard would
  measure the AI against itself.
- **A second person checks it.** Write your name in `annotated_by` and theirs in
  `checked_by`.
- **Copy the words from the document exactly.** Do not reword or fix typing mistakes.
  Spacing and curly or straight quotes do not matter.
- **Mark only what the document says.** Do not add requirements you think are missing:
  the scorecard counts anything TestoriumZ adds on its own as "invented".
- **Start small.** Every part of the sheet is optional. Begin with `documents` and
  `requirements`; add the other parts when the stage that uses them is built.

## Where the files go

The documents are confidential, so they are kept in the object store (MinIO), never in
the application folder or in git. One **document set** is one folder:

```
corpus/<set name>/              for example corpus/retail-shop-brs/
    shop-brs.docx               the document (or several documents)
    expected.json               your answer sheet
    produced.json               written later by TestoriumZ; do not edit it
corpus/baseline.json            the saved numbers; changed only by --write-baseline
```

Use a short set name with letters, digits and dashes. An admin can upload the files in
the MinIO console: `http://localhost:<port>`, where the port is `TZ_HOST_PORT_MINIO_CONSOLE`
in `.env` (9001 by default), into the bucket named by `TZ_S3_BUCKET` (`tzv3` by default).

## The answer sheet (`expected.json`)

A blank template. Delete the parts you do not fill in:

```json
{
  "about": {
    "industry": "",
    "language": "",
    "annotated_by": "",
    "checked_by": ""
  },
  "documents": [
    { "file": "", "role": "" }
  ],
  "requirements": [
    { "id": "", "quote": "", "actor": "" }
  ],
  "contradictions": [
    { "quotes": ["", ""] }
  ]
}
```

### `documents`: each file in the set

| Field | What to write |
|---|---|
| `file` | The file name, exactly as uploaded: `shop-brs.docx` |
| `role` | What the file is for, such as `brd` or `annex`. Once the list of document roles exists, the check refuses any other value. |

### `requirements`: each thing the system must do or be

| Field | What to write |
|---|---|
| `id` | The document's own number for it, such as `FR-12`. Leave it out if the document has none. |
| `quote` | The exact words from the document. Required. One requirement per entry: if a sentence holds two requirements, make two entries, each quoting its own part. |
| `actor` | Who the requirement is for: the user, role or system that does it or gets it, such as `Customer`, `Clerk` or `Payment system`. Use the document's own word, and the same spelling every time. |
| `stated` | Leave it out. Write `false` only for a requirement the document clearly implies but never writes. |

How a found requirement is matched to yours, in this order: the same `id`; else the same
words; else the same `actor` and mostly the same words (one quote inside the other, or
at least 60 % of the words shared). So a correct `actor` helps the matching.

### `contradictions`: two places in the document that disagree

| Field | What to write |
|---|---|
| `quotes` | The two passages, each copied exactly, for example `["Refund within 30 days", "Refund within 14 days"]` |

### Later parts

`sections`, `relations`, `criteria` and `findings` are used by later stages (V3b to V10).
Their fields are checked by `--check-corpus`; this guide will describe them when those
stages are built.

## Check your file

After uploading, run the check. It lists every problem with its place in the file, such
as `requirements[3].quote is empty`:

```
docker exec tzv3-api python -m testoriumz.scorecard --check-corpus
```

`<set name>: OK` means the sheet is ready.
