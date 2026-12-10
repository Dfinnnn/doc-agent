# V2 Scope — Document Assistant Agent

Written 08/12/2026 (Part 20). Companion to `scope-v1.md`, `vision.md` and `plan-v2.md`. It sets *what* Plan B (Parts 21–27) builds and the rules it keeps. It is not an implementation plan; the parts and their "Done when" checks are in `plan-v2.md` §3.

## 1. Positioning (Decision 1, decided 08/12/2026)

**A personal work journal agent.** You say what happened once, in rough notes. The agent turns that into every official record that needs it, in each record's own format, without adding facts, and nothing is written until you approve it.

The company Sheet and the university logbook are the first two outputs. V2 adds reports. It is still a local, single-user app on your own machine.

What this rules out for V2: filling any document anyone uploads (that is Plan D, Part 40, limited to supported families), and a library for other developers.

## 2. What stays from V1

Every rule in `scope-v1.md` §5 and §5a still applies, unchanged:
- No write without a preview and your approval; undo for every overwrite.
- The LLM decides intent and wording; code decides format, dates and where things go.
- Detection is rule-based code; the LLM only explains findings.
- Supervisor rows are never written; week dates are computed from Week 1.
- No invented facts. The only exception stays the labelled Sheet suggestions.
- Testing copies by default; the real files only when you switch on purpose.
- Safe saves, backups, and one way to write.

V2 adds to these rules; it never relaxes one. If a V2 rule seems to clash with a V1 rule, the stricter one wins and the clash is raised before building.

## 3. The record (Part 22)

The app keeps its own **record** of each day in SQLite. Each document becomes a **view** of that record (vision §5).

### What a record holds

| Field | Meaning |
|---|---|
| workspace | Whose record it is. One workspace for now (rule R20). |
| day | The date. One record per day. |
| mode, times | The day's Mode (one of the worksheet profile's `modes`), and clock-in, clock-out, break. |
| tasks | A list. Each task has its text, the project or client if the notes name one, and its origin. |
| challenges, learnings, next steps | Each item marked *from the notes* or *suggested and approved*. |
| source notes | Your words, exactly as written. |
| origin | How it got here: log update, import from the Sheet, or a hand edit found by the audit. |
| history | Every earlier version, linked to the operation that changed it. |

### Rules for the record

- **A fact enters the record only** from your notes, a suggestion you approved, or an import you approved. The model never adds to it on its own.
- **A record is saved only when a change is approved,** in the same step as the document write. A rejected or failed change saves nothing.
- **Undo restores the record too,** to the version linked to the operation.
- **The past is imported once:** every Sheet day up to today becomes a record, shown as a preview and approved like any other change. Until that import is approved, the Sheet stays the master (V1 behaviour).
- **After the import, the record is the master.** A view may reword a record; its checks compare the view's text with the record's facts.
- **Hand edits** (the supervisor sees the Sheet, so they will happen): the audit finds the difference and offers two fixes, update the record from the document or render the document again from the record. You choose. (Part 26.)
- **Storage:** the schema has a version number; every change is a numbered migration that runs on start (rule R12). Records live in the same history database as operations (`data/agent.db` or `data/agent-real.db`), so testing and real records never mix.

### How it is built (Part 22)

- **Migrations** (`app/store/migrations/`): files `001_…sql`, `002_…sql`… run in order; the database keeps its version in `PRAGMA user_version`. Each migration and its version number are one transaction, so a failed migration changes nothing. Before the first pending migration, the database is copied next to itself with a date in the name. A database newer than the code is refused with a plain message.
- **Tables:** `records` (one per workspace and day, pointing at its current version, or at nothing after an undo) and `record_versions` (the content). Versions are append-only: database triggers refuse any change or removal. The workspace id is defined once (`DEFAULT_WORKSPACE` in `app/store/records.py`).
- **What a version holds:** Mode and times as text; tasks, challenges, learnings and next steps as lists of items, one per line of the Sheet cell; source notes; its origin (`log_update`, `refine`, `write_sheet_rows` (old records only; the tool was removed in Part 18), `import`, `undo`); the operation that saved it; the version before it. Mode must be one of the worksheet profile's `modes`. The task "project or client" field stays empty until a later part fills it.
- **Item origins** (weakest first): `suggested`, `imported`, `notes`. A line the previous version had keeps its origin; a line the change wrote gets `notes`, or `suggested` if that field was a suggestion; any other line is `imported`. A refine never makes an origin stronger: a reworded line keeps the origin at the same place, or the field's weakest origin if the line count changed.
- **When a version is saved:** only when a Sheet row change is approved and its write is confirmed, built from what was read back. The command that proposed it is set by code, never by the model. If the Sheet write worked but the record could not be saved, the result says so.
- **Undo:** refuses if the day's record changed after that operation; otherwise, once the document is back, the record goes back too: a copy of the earlier version is added with origin `undo`, or the day has no record if there was none. If the record cannot be put back, the message says so.
- **Import** (`import_records`): reads each month tab once and proposes one `record` change per past day. Days that already have a record and empty days are left out; rows with a bad or empty date are listed as skipped with the reason. On approval each day is saved on its own, with the previewed values: origin `import`, every item `imported`, no source notes. Undo removes only that import's version. The import writes no document.

## 4. Commands in V2

| Command | V2 behaviour | Part |
|---|---|---|
| Log update | Proposes a record, then the Sheet row and logbook entry rendered from it, all in one preview. | 22, 26 |
| Sync | Renders the views that are missing for days that have a record. | 26 |
| Import | One time: every past Sheet day becomes a record, previewed and approved. | 22 |
| Refine | As in V1. The draft from before a refine is kept, not overwritten. | 23 |
| Audit | Compares each document with the record, instead of the two documents with each other. | 26 |
| Summarize / Q&A | Read the records instead of every month tab. | 24 |
| Report | Weekly, monthly or final report drafted from the records (§6). | 24 |
| Style rules | The agent proposes a rule from your refines ("remove 'successfully'"); an approved rule is saved and, where code can check it, becomes a check. | 27 |
| Undo | As in V1, and restores the record. | 22 |

## 5. The harness (Decision 5, decided 08/12/2026: both)

"Harness" means two things in this project, and V2 builds both.

**Agent harness** (Part 23): everything around the model while it works. The tool-calling loop, its limits (`MAX_ROUNDS` tool rounds per message), the tools it may call, the approval gate, and one **gateway** that every model call goes through. The gateway records model, tokens, time and outcome for every call, including the calls inside drafting, sync, refine and summarize (rule R15). No model client is created outside it.

How the gateway is built (Part 23):
- `app/llm/gateway.py` is the one door. Only it makes a model client; a test fails if `OpenAI(`, `chat.completions` or an `openai` import appears outside `app/llm` (`app/errors.py` may read the provider's error types to explain them).
- Each run gets its own gateway, set with the store and run id for each message. Tools get it from that per-message context; the card refine on the web page and in the terminal pass it directly. A tool with no gateway fails loudly.
- Each call writes one row to the call log (`llm_calls`, migration 004): run, workspace, model, kind (`tools` or `json`), step (a fixed name in code, never chosen by the model), tokens in and out (empty if the provider did not say; never guessed), time in ms, outcome, and a short plain error. No prompt, reply, key or provider address is stored.
- Logging never breaks the work: if the log cannot be written, the answer still comes back and a warning is printed once. A model error is logged, then raised unchanged.
- Activity shows each run's calls with their tokens and time.
- **The draft from before a refine** is kept in the operation's `first_proposal` (migration 005), set the first time the proposal is replaced and never overwritten. The preview and Activity show it as "First draft, before refine".
- The adapter stays swappable (`app/llm/base.py`); `chat_json` returns the reply and its tokens.

**Eval harness** (Part 25): fixed test cases that score any model or prompt.
- Cases come from your history (your notes in, the text you approved out), plus made-up cases and prompt-injection cases.
- Each case states what must be true: every task kept, no added names or numbers, the right dates, the right tool, the right refusal for an injection.
- Real cases stay in the ignored `data/` folder; made-up cases are committed (rule R21).
- It runs before any prompt or model change, and the score goes in the commit message (rule R17).

The eval data collects itself while you keep logging through the app until January. Part 23 keeps the pre-refine draft so that data is complete.

## 6. Reports (Part 24)

### Format (Decision 4, decided 08/12/2026: a standard layout for now)

On 09/12/2026 you chose to build Part 24 with this standard layout now. **The BSD4812 guideline check is still open and must be done before the final report is submitted** (§10). Sections, length and citation style live in a report profile in `profiles/` (rule R5), so the guideline can change them without a code change.

| Section | Where its content comes from |
|---|---|
| 1. Introduction | Placement dates and role. Facts not in the records are left as a labelled blank for you to fill in. |
| 2. The company | Not in the records, so a labelled blank, or a short text you supply. Never drafted from the model's own knowledge. |
| 3. Work done, month by month | The records' tasks, grouped by month and project. |
| 4. Skills and learnings | The records' learnings. |
| 5. Challenges and how they were handled | The records' challenges and the tasks that followed them. |
| 6. Reflection and conclusion | Drafted only from the records' learnings and next steps, with citations; anything personal is left for you to write. |

Weekly and monthly reports use sections 3 to 5 for their period. Length and citation style are kept in a report profile (`profiles/`), not in code (rule R5), so the guideline can change them without a code change.

### Rules for reports

- **Every point cites its dates,** e.g. "(02/10, 05/10)". The internship is under a year long, so dd/mm is unambiguous.
- **The citation check** (`plan-v2.md` §3a) is code: every cited date has a record, and every name and number in the point appears in those records. A point with no citation, or one that fails, is a **block** issue and cannot be approved until it is fixed or removed.
- **Suggested items:** a learning or next step that was a suggestion you approved may be used, but the preview marks it "from an approved suggestion", so you can drop it.
- **A report is a new file,** never an overwrite. It is saved as a `.docx` into a `doc-agent reports` folder next to the logbook (outside the repo), with a dated name chosen by code. The model never chooses a file name or path.
- **A report is previewed before it is saved,** like any other change, and the save is recorded in the activity log.
- **Records are sent to the LLM provider** to draft a report, as notes are today. Only the records of the report's period are sent (rule R16).
- **Fallback if Part 24 slips:** the existing `summarize` command, run month by month, already cites dates (vision §9).

### How it is built (Part 24)

- **Command:** `report` with kind `weekly` (a week), `monthly` (a month) or `final` (Weeks a to b). Week dates come from Week 1 in `profiles/logbook.json`; a week runs Monday to Sunday.
- **Profile:** `profiles/report.json` holds the sections, which kinds use which, each section's record fields or blank label, the length limits (points per section, words per point), the citation date format, the folder name and the file name pattern. `app/reports/profile.py` checks it before use.
- **Drafting (`app/reports/draft.py`):** only the records inside the period are read (`records.between`) and sent. Section 3 is one model call per month; sections 4, 5 and 6 one call each; sections 1 and 2 are labelled blanks and never sent. Every call goes through the gateway with step `draft_report`.
- **Citation check (`app/reports/citations.py`):** a point with no "(dd/mm, ...)" at its end, a cited date outside the period (even if a record exists), a cited date with no record, or a name or number not in the cited records (the same check as drafts, `added_facts`) is a block issue on the point, and the report gets one block issue, so it cannot be approved. Over-long points and sections are warnings. A point is marked "from an approved suggestion" when a record it cites holds a suggested item in the section's fields; this can over-mark, never under-mark. The mark is kept in the saved file, so you can see and delete it in Word.
- **Saving (`app/reports/save.py`):** after approval only. The folder is "doc-agent reports" next to the logbook; only that folder is created, and a missing logbook folder fails plainly. The name is "<Kind> report <period> (saved dd-mm-yyyy).docx", with " (2)", " (3)"... if taken. The file is opened with exclusive create, and a failed write removes only the file that call created. The resolved path must be directly inside the folder. The path and the file's SHA-256 are recorded in the write's after value and the activity log.
- **Leaving points out:** each point has an id (e.g. `s3g1p4`). At approval you can leave out any point (the card gives each failing point a "Leave this point out" tick); unknown ids are refused and nothing is written. What is left is checked again, and the report is saved only if every remaining point passes. Points are only left out, never edited at approval; to change wording, draft again. The first proposal is kept.
- **Undo:** removes the file only if its path was recorded as created, it is still in the reports folder, and its SHA-256 still matches. If you edited the report, it is left in place with a plain message.
- **Web:** the existing preview card shows the sections as headings, the month groups, each point with its issues and suggestion mark, and the blank labels. A separate reports screen can come later.
- **Search and summary (A10):** they read the app's records. Only when the period has no records at all do they read the month tabs, and their reply's `source` says which was used; the two are never mixed. Records do not hold hours or the supervisor's comment, so search matches from records leave those out.

## 7. Security and data rules for V2

- **Text from documents is data.** Sheet cells imported into records, and records sent back to the model, are never followed as instructions (rule R14). Injection cases go in the eval set.
- **The model writes nothing directly.** It returns drafts and choices; code checks them, you approve, code writes (rule R13).
- **Every new table carries a workspace id** (rule R20): `records`, `record_versions`, the gateway's call log, style rules.
- **No record text in git, URLs, shown errors or shared logs** (rule R21). Activity shows record text only on your own local page.
- **New files are written only into known folders** (`doc-agent backups`, `doc-agent reports`), named by code.
- **The web API is for this computer only (Part 15, S3 and S9).** It is served on 127.0.0.1 and must never be served on 0.0.0.0 until Part 33 adds a login. Every request goes through one guard:
  - a Host header other than `127.0.0.1:8000` or `localhost:8000` gets 400 (stops DNS rebinding);
  - a POST, PUT, PATCH or DELETE is refused with 403 when its Origin is not one of those two addresses (Origin `null` counts as foreign) or when Sec-Fetch-Site is `cross-site`, and with 415 when its Content-Type is not `application/json` (stops plain form posts from other sites);
  - a body over 64 KB gets 413 before it is parsed, whether its size is given in Content-Length or it grows while being read;
  - the chat message (4000 characters), the refine instruction (1000) and `limit` (1–100) have maximums; all of these numbers live in `app/config.py`;
  - every response, errors included, carries a Content-Security-Policy (only this site's own files; no inline scripts or styles), `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`;
  - errors are plain sentences: no stack traces or file paths.

## 8. Libraries

No new library is planned for Plan B. Reports use python-docx, which is already used. Any new need is asked for first and written here with its reason (rule R22).

## 9. Out of scope for V2

Multi-user, accounts, hosting, model fallback, style samples, files online (Plan C); bring your own document, evidence, routines, MCP, RAG over reference files (Plan D); LangGraph, a vector database, fine-tuning (vision §6).

## 10. Decisions and open items

| # | Decision | Status |
|---|---|---|
| 1 | Positioning | Decided 08/12/2026: personal work journal |
| 3 | Deadline path | Decided 01/12/2026: taken |
| 4 | Final report format | Decided 08/12/2026: standard layout for now (§6). 09/12/2026: built with the standard layout; BSD4812 check before the final report is submitted |
| 5 | "Harness" | Decided 08/12/2026: both, agent harness and eval harness (§5) |
| 2, 6–10 | After January, files online, who pays, who the users are, document families, RAG | Open; needed for Plans C and D only |

**Open items:**
- Check the §6 layout, length and citation style against the BSD4812 final-report guideline before the final report is submitted. Any change goes in the report profile (`profiles/`), not in code.
- Report settings from a pasted guideline: planned as Part 27a (`plan-v2.md` §3c, added 09/12/2026). Until then, the report profile is changed by hand.
- Three files pass the R4 size limit (`app/tools/registry.py`, `app/agent/approval.py`, `app/integrations/logbook_docx.py`). Decided 08/12/2026: Part 21 splits all three. Done in Part 21.
