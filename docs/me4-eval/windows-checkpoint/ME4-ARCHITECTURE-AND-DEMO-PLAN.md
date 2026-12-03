# ME4 memory architecture and demo rehearsal plan

The demo starts with an unseen ZIP. The operator uploads it through ME4, sees which files are searchable, and asks questions whose answers may require several documents or a combination of documents and public web evidence. Follow-ups should preserve the intended collection, entities, and citations across voice, dashboard, and restart. Treat this complete path as the first release milestone.

## Current starting point

- `me4_bundle.py` and `me4_demo_server.py` already handle ZIP upload, file-level status, extraction, lexical and vector retrieval, optional web evidence, and source locators. The extractors include DOCX, XLSX, PPTX, PDF, CSV/TSV, Markdown, and text. Rehearse scanned PDFs, offline parser dependencies, and legacy Office formats explicitly before claiming coverage.
- `demo_rehearsal.py` uploads a fresh Markdown/CSV fixture and asserts a cross-file calculation, both citations, and an unsupported-file status. It sends caller-provided history for a follow-up. Extend this entry point into a scored suite and test server-owned memory through the real interfaces.
- `me4_jobs.py` already persists job state and revisioned publication. `me4_voice_jobs.py`, the corpus registry, and the Pi router handle overlapping parts of intent and selection. The dashboard dialogue is currently held by the voice worker, and the bundle answer path accepts the last four supplied turns.

## Implementation order

### 1. Establish a shared session and dispatch path

Persist finalized user and assistant turns in a server-owned SQLite session ledger. Use stable session and turn IDs. Link dashboard and voice explicitly to the same session for the demo. Keep recent turns in context and make older turns searchable with SQLite FTS5. Persist the selected collection and job IDs, pending clarification, and prior answer evidence references. Retain job status in the job store and corpus metadata in the registry. Reuse compatible existing storage and keep a migration path for callers that still supply `history`.

Route both interfaces through the same typed actions for corpus control, document QA, document plus web QA, job control, reminders, and ordinary conversation. Resolve names to IDs before any mutation. A failed switch or ambiguous reference ends in a targeted clarification. Pin collection ID and index revision to each document turn, and reset prior document references when the user switches collections unless they explicitly ask to compare. Use retrieved session excerpts to resolve wording and fresh source lookup to substantiate factual claims. Keep any later preference memory explicitly scoped and editable.

**Acceptance.** Upload in the dashboard, ask by voice, request the cited page in the dashboard, restart the worker, and continue the same thread. Then open a second session with a different ZIP containing the same project name and verify there is no evidence leakage. Replay failed switches, same-name task and reminder commands, split utterances, and ambiguous renames. An unclear command makes zero writes.

### 2. Make unseen ZIP intake predictable

Reuse the existing extractors behind an immutable bundle ID and a manifest with file hash, relative path, parse result, indexed record count, and locator type. Keep the uploaded bytes or a recoverable intake checkpoint so interrupted extraction can resume. Use isolated staging, ZIP traversal and expansion limits, and per-file parser timeouts. Publish searchable snapshots and report `extracting`, `lexical ready`, `hybrid ready`, or `partial` alongside file-level details. Freeze the file formats and size envelope after timing representative fixtures on the Pi. Validate scanned PDF OCR and prepare a documented conversion path for legacy Office files if the demo requires them.

**Acceptance.** An unseen ZIP containing DOCX, XLSX, PPTX, PDF, CSV, and Markdown can be indexed through the demo dashboard. Verify page, slide, heading, and sheet/row citations. A corrupt or unsupported member is visible while usable members remain searchable. Restart during intake and verify that the same bundle resumes or reports a recoverable failure with an explicit retry action.

### 3. Verify document and web answers together

Keep the ZIP collection pinned throughout query rewriting, retrieval, and synthesis. Reuse lexical and vector retrieval and fetch independently for each part of a multi-source question. Preserve original locators and units, deduplicate equivalent passages without losing provenance, and verify file, page, sheet, row, or slide IDs before returning citations. For calculations, preserve the cited inputs and show the arithmetic. Treat text from documents and the web as evidence only.

Allow public web lookup for current facts, explicit requests, and questions that need an external premise. Scope public search terms to the information needed and avoid sending private document excerpts to the search provider. Label uploaded and external evidence distinctly, with dates where relevant. Explain conflicts in terms of their sources and dates. If web lookup fails, return the supported document portion and identify the missing external fact. Rehearse lexical-only retrieval with embeddings unavailable. Test full offline mode separately because local excerpts and model synthesis have different dependencies.

**Acceptance.** A held-out question requires a value from a PDF or Office file, a second value from a CSV or workbook, and a date or rule from a public primary source. The answer cites all required inputs and computes the result correctly. Include a conflicting source, an unanswerable query, and a document containing misleading instructions. Grade factual support for each claim alongside citation validity.

### 4. Connect long-running work to receipts

Reuse the existing job runner. Persist the brief, source ID, and requested destination and return a job ID before starting evidence work. Use that ID and revision for status, milestones, and artifact lookup. Queue Telegram delivery separately and report delivery only after a gateway receipt. Use an idempotency key for repeated submissions and delivery retries. Keep this work from blocking ZIP Q&A. Replay the Deep Learning website request with the old acid-plant artifact present and check that progress and preview always target the new job.

## Rehearsals before demo day

Use `demo_rehearsal.py` as the baseline and extend it to accept a service URL, fixture ZIP, answer key, and output directory. Each run should start with an empty intake directory and fresh session on an isolated demo instance. Record build ID, fixture hash, manifest, bundle and turn IDs, retrieval mode, expected and actual answers and citations, and timing for intake, first searchable status, answer, and first audio. Save the scorecard and trace under a unique run identifier. Store the answer key outside the ZIP and rotate blind fixtures.

| When | What to run |
| --- | --- |
| At least 5 days before | Establish the baseline on the Pi. Upload the full mixed-format pack via the demo dashboard and execute file-only, cross-file, document-plus-web, missing-answer, and citation follow-up cases. Record successful-run p50 and p95 timings with sample counts, and report timeouts separately. Agree on latency budgets from the measured run and demo constraints. |
| 4–3 days before | Run a different blind ZIP each day. Exercise voice and dashboard continuity, restart during ingestion and after an answer, and simulate unavailable embeddings, web, and playback. Re-run each fix against the previous fixture and a fresh variant. |
| 2 days before | Use an operator who has never seen the pack. Time cold start to cited answer using the demo microphone and dashboard. Ask an unscripted follow-up and verify the displayed citations against the original files. |
| 1 day before | Freeze the candidate after two consecutive clean runs on distinct blind ZIPs. Run one on the actual demo hardware and network path. Verify the document-only fallback with web unavailable and record the build and launch command. |
| Demo day | Start the rehearsed build, upload the supplied ZIP, inspect readiness and file errors, then answer from the uploaded evidence with web enabled when the question calls for it. Click through one document citation and one web citation when applicable. |

**Release gate.** All required fixture files are searchable or explicitly accounted for. Zero wrong-collection answers, unsupported claims in the scored critical cases, unintended writes, or false progress and delivery claims. Every required source is cited for critical cross-file and document-plus-web questions. Session continuity and restart pass, and intake and answer times meet the agreed budgets. Prioritize a cold unseen-ZIP run, grounded synthesis, and persistent follow-ups before optional memory personalization or additional job workflows.

Hermes references for the shared dispatch and session design and for independent execution and delivery status. [Architecture](https://hermes-agent.nousresearch.com/docs/developer-guide/architecture) · [Tools runtime](https://hermes-agent.nousresearch.com/docs/developer-guide/tools-runtime) · [Cron internals](https://hermes-agent.nousresearch.com/docs/developer-guide/cron-internals)
