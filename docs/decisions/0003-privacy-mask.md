# 0003: Mask personal data and secrets before any AI call

- **Status:** Accepted on 2026-12-12 by the user, with the answers below.
- **Date:** 2026-12-12
- **Stage:** V2 (Measure and privacy)
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V2, Tasks 2.0a, 2.0c, 2.2
- **Builds on:** decision 0001 (LLM layer, no new dependency); the reference product's
  decision 0080 and the 22-phase plan's Tasks 1.2 and 1.3 (read, adapted)
- **Stage sheet:** `docs/stages/v2-measure-privacy.md`

## Context

Business documents contain email addresses, phone numbers, sometimes card or bank numbers,
and now and then a password or an API key pasted into a "test environment" section. From
V3b on, document text goes to the AI provider. None of those values must leave the
installation, and none must be kept in the answer cache.

## Decisions

### M1: What is masked: format rules, not content rules

| Kind | Rule |
|---|---|
| `EMAIL` | the shape of an email address |
| `PHONE` | `+`, digits, spaces, brackets, hyphens; 10 to 15 digits in all |
| `CARD` | 13 to 19 digits that pass the Luhn check (an invalid number is kept) |
| `IBAN` | two letters, two digits, then groups of four |
| `SECRET` | the **value** after `password`, `passwd`, `pwd`, `secret`, `api key`, `access key` or `token` followed by `:` or `=` (6 or more characters); the label stays |

These are shapes, not meanings, so they work in any industry and language and do not
break the "no hard-coded content" rule. **Business values are never masked:** amounts,
dates, percentages and requirement IDs pass unchanged, and a test proves it.

**Not masked** (point to confirm 1): **personal names and postal addresses.** No format
rule finds them reliably, and a name-recognition model would be a new dependency.
Secrets written without a label (a bare key in a table cell) are also not found.

### M2: Placeholders

- A value becomes `«KIND_xxxxxx»`: the first characters of a SHA-256 of a salt plus the
  value, made longer only if two values would collide.
- **The same value always gets the same placeholder** for the same salt, so the AI sees
  consistent text and the answer cache keeps working.
- The salt is a new secret setting, `TZ_PRIVACY_MASK_SALT`, required outside local and
  test (like the other keys in `.env`).

### M3: Where masking happens: inside the gateway

The 22-phase plan wraps the provider. In V3 every module already calls `LlmGateway`
(decision 0001), which owns the answer cache. So masking goes **inside the gateway, before
the cache**:

1. mask the system text and the prompt;
2. compute the cache key from the **masked** text and look it up;
3. call the provider with the masked text;
4. store the **masked** answer in the cache;
5. **unmask** the parsed answer and its raw text, and return them.

So the provider and the cache only ever see masked text, and the code checks that follow
(quotes against the document, `verify_quote`) see the original values. A placeholder the
model changed cannot be unmasked; the quote check then fails and the item is rejected,
which is the safe outcome.

`embed()` masks each text the same way, so stored vectors and search queries match.

### M4: Logging

One `llm_masked` log line per call, with **counts by kind only**
(`{"EMAIL": 2, "SECRET": 1}`), never a value or a placeholder. The existing rule stays:
prompt text is never logged.

### M5: On by default, with a switch per project

- **On by default** for every project. The 22-phase plan started with it off until the
  scorecard showed no loss; V3 has no AI stage yet, so the scorecard baseline is taken with
  masking on from the start.
- The setting `TZ_PRIVACY_MASK` (default `true`) turns it off for the whole installation,
  for example on a machine that only ever sees made-up documents.
- Per project (point to confirm 2): a `privacy_mask` flag on the project (default on). Only
  an **admin** can turn it off, through `PUT /projects/{project_id}/privacy-mask`, and the
  change is logged with who did it. A switch on Team & environments shows it.
- **Turning it on or off changes what is embedded and cached**: cached answers stop
  matching and documents are embedded again on their next run.

### M6: Quarantine at upload (R2.1)

- When a file's extracted text contains a `SECRET` (M1), the file is **quarantined** and
  not read further. Personal data alone does not quarantine a file: it is masked at every
  AI call anyway.
- A BA (`manage_requirements`) **releases** it (from then on only the masked text is used)
  or **rejects** it. The original file is never deleted.
- V2 builds the pure check `quarantine_reasons(text)`. **Uploads do not exist until V3a**,
  so the `quarantined` status, the stop in the reading job and the two routes are built in
  V3a, on its documents table (point to confirm 3).

## Points confirmed by the user (2026-12-12)

1. Names and postal addresses are not masked; unlabelled secrets are not found (M1).
2. A per-project switch that only admins can turn off, built in V2 (M5).
3. Quarantine: the pure check in V2, the wiring in V3a (M6).

## Consequences

- No AI call can skip masking: every module calls the gateway, and the gateway masks.
- The safety test "secret leakage" (Task 2.3) proves that, with masking on, the provider's
  recorded inputs, the cache and the log lines hold no seeded secret or email.
- A long reference or account number of 10 to 15 digits may be taken for a phone number.
  The AI then sees a placeholder, and the original comes back in the answer; recall may
  drop a little on such documents, which the scorecard will show.
