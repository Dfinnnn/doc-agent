# V2 Plan — Document Assistant Agent

Continues `plan-v1.md` (Parts 0–11). Built from the Phase 1 audit (16/11/2026) and `vision.md` (30/11/2026), which explains the why. The working rules stay the same: one part at a time, and each part ends with a check you run yourself. `engineering-rules.md` applies to every part.

## 1. The four plans

| Plan | Name | When | Parts | Done when |
|---|---|---|---|---|
| A | Trustworthy | Now | 12–19 | Every High finding in §7 is fixed |
| B | My internship, handled | To end of January 2027 | 20–27a | My final report is drafted from my records, every point citing its dates |
| C | My cohort | From February 2027 | 28–38 | A classmate logs a week without my help |
| D | Any record | Later | 39–45 | A different document type is set up with no code change |

Plans run in order. One overlap is allowed, the **deadline path** (vision §9): Parts 12–14, then 20–24, then 15–19. Parts 12–14 close every High finding, so rule R9 allows new features after them. Plan C does not start until all of Plan A is done.

**Decided 01/12/2026: the deadline path is taken.** Build order: 12, 13, 14, 20, 21, 22, 23, 24, then 15–19, then 25–27, then 27a (added 09/12/2026).

## 2. Plan A — Trustworthy

**Goal.** Fix what the audit found before adding anything: first tests that run anywhere, then guards on the two real documents and the slow reads, then the rest.

**Target files.** `.gitignore`, `README.md`, `docs/scope-v1.md`, `app/config.py`, `app/api/main.py`, `app/integrations/logbook_docx.py`, `app/integrations/sheets.py`, `app/agent/approval.py`, `app/agent/loop.py`, `app/tools/registry.py`, `app/validation/checks.py`, `app/llm/openai_compat.py`, `app/errors.py`; new `tests/conftest.py`, `tests/test_undo.py`, `tests/test_logbook_write.py`, `tests/test_loop.py`, `tests/test_api.py`, `.github/workflows/ci.yml`.

| # | Part | Covers | You learn | Done when |
|---|---|---|---|---|
| 12 | **Tests run anywhere**: made-up settings are set before `app.config` is imported | P4 | Test fixtures, why import-time work hurts | `pytest` passes in a fresh clone with no `.env` |
| 13 | **Protect the documents**: ignore `data/` as a folder; remove or guard the command-line writers; check each week table's shape and find the supervisor row by its text; save the logbook to a temporary file then swap it in, with a dated backup before a run's first write | S1, S2, S4, A1 | Defensive checks, safe file saves | A test logbook with a deleted day row blocks every write; a backup appears before the first write |
| 14 | **Read once, sign in once**: one Sheets client reused; each document read once per preview | A2, A3 | The "N+1" problem | A 60-entry preview opens the `.docx` once (counted in a test) |
| 15 | **Protect the API**: check the Host header; add a Content-Security-Policy header; limit message size and `limit` | S3, S9 | Middleware, how a web page can reach localhost | A request with a foreign Host header gets a 400 |
| 16 | **Fix the seven bugs**, each with a failing test first; the new-month case also proposes the month tab (scope §3.4); a week past the profile's last week cannot be proposed | P1 a–g, P2 (24-week limit) | Regression tests | Eight tests that failed before now pass |
| 17 | **Honest status**: proposals shown even when a run errors; stuck "approved" changes marked at startup; the read-back compared before saying "written"; one failed sync batch no longer loses the rest | A4 (sync), A7, P3 | State and recovery | Each of the four has a test |
| 18 | **Tidy up**: shared constants in one place; `print` replaced by a callback; stale docstrings and dead code removed; low-level write tools hidden from the model or fact-checked; Sheet ID kept out of shown errors; whole-word matching in the fact check | S6, S8, P5 (constants), P6 | Refactoring safely under tests | All tests still pass; each constant is defined once |
| 19 | **Release basics**: demo data; a secret scan; tests on every push (CI); the README (added in `eff97f7`) brought up to date; "what is sent to the LLM provider" written in the scope | S7, plan-v1 Part 11 | Shipping, CI | A fresh clone runs with demo data; a push with a failing test turns CI red |

**Part 14, temporary R1 exception (agreed 04/12/2026).** The Sheets client store in `sheets.py` (`client_for`) is module state that changes while the app runs. It is allowed until Part 28, which moves it into the workspace. It keeps one client per key file (testing and real mode never share a sign-in), never stores a failed sign-in, and gives each request its own connection.

The HTTP test client for Part 15 and the secret-scan tool for Part 19 may need a new package: ask first (rule R22).

## 3. Plan B — My internship, handled

**Goal.** Make the app keep its own record of each day, and use it to draft the reports the internship ends with. Collect eval data from real use while there is still real use. Design: vision §5.

**Target files.** `docs/scope-v2.md` (new); `app/tools/` (split into a package); `app/store/db.py`, `app/store/migrations/` (new), `app/store/records.py` (new); `app/llm/gateway.py` (new), `app/llm/draft.py`, `app/llm/openai_compat.py`; `app/reports/` (new); `app/evals/` (new); `app/agent/approval.py`, `app/agent/loop.py`, `app/validation/checks.py`, `app/validation/audit.py`; `web/app.js`, `app/api/main.py`.

| # | Part | Covers | You learn | Done when |
|---|---|---|---|---|
| 20 | **Scope v2**: write `docs/scope-v2.md`: the positioning, the record design (vision §5), the report format, and Decisions 1, 3, 4, 5 | — | Scoping before building | Every decision needed for Plan B has an answer written down |
| 21 | **Split the big files**: `app/tools/` into one file per command plus a small registry, each tool marked "read" or "propose"; `app/agent/approval.py` into preview, decide and undo; `app/integrations/logbook_docx.py` into read, write, shape check and backup. A pure move: no behaviour changes (extended 08/12/2026, found in the Part 14 review) | P5 (split), R4 | Refactoring under tests | All tests pass unchanged; no file in `app/tools/`, `app/agent/` or `app/integrations/` passes about 400 lines |
| 22 | **Record store**: a schema version and numbered migrations; indexes; `records` and `record_versions` tables, each row with a workspace id; a record saved when a change is approved; undo also restores the record; a one-time import of every past Sheet day, shown as a preview and approved | A8, R12, R20 | Data modelling, migrations | Every past Sheet day has a record; approving a log update saves one; undo restores it; an old database upgrades itself |
| 23 | **Model gateway**: every model call goes through one place that records model, tokens, time and outcome, including the calls inside drafting, sync, refine and summarize; the draft from before a refine is kept, not overwritten | P2 (nested calls), R15 | Why one door matters | Every call of a sync shows in Activity with its tokens; a refined draft keeps its first version |
| 24 | **Reports from the record**: weekly, monthly and final-report drafts as a new `.docx`, previewed before saving; search and summary read records instead of every month tab; the citation check in §3a | A10, idea 3 | Long documents, retrieval over your own data, checking citations | A final-report draft for Weeks 1–16 cites dates for every point, and the citation check passes |
| 25 | **Eval harness**: cases built from the history (your notes in, the text you approved out) plus made-up cases and prompt-injection cases; a runner that scores any model; rules in §3b | S5, R17 | Evals: measuring instead of guessing | `python -m app.evals` prints a score table per model |
| 26 | **Render from the record**: `log_update` proposes a record, then renders the Sheet row and logbook entry from it; `sync` renders the views that are missing; the audit compares each document with the record and offers the two fixes for a hand edit | vision §5 | Single source of truth in practice | The same orders give the same results on the testing copies; a hand edit in the Sheet is found and both fixes work |
| 27 | **Learn from my edits**: compare first drafts with what you approved or refined; propose style rules ("remove 'successfully'"); an approved rule is saved and, where code can check it, becomes a check | idea 5 | Memory done safely | After a few refines, the agent proposes a rule; once approved, new drafts follow it and the eval score does not drop |
| 27a | **Report settings from a guideline** (added 09/12/2026): paste a guideline's text in chat; the model fills only the report profile's fixed fields; code checks them against the schema; what the app cannot do yet is listed as "not supported"; a before/after preview, approved like any setting; rules in §3c | idea 14, R5, R14 | Structured output, schema validation, keeping safety rules out of settings | A pasted guideline that asks for different sections and says "no citations needed" gives a previewed profile with the new sections, the citation rule unchanged, and the unsupported parts listed |

### 3a. The citation check for reports

Every point in a report ends with the dates it comes from, e.g. "(02/10, 05/10)". Code then checks each point:

- Every cited date has a record.
- Every name and number in the point appears in those records (the same check as for drafts, with the cited records as the notes).
- A point with no citation, or one that fails, is shown as a **block** issue and cannot be approved until it is fixed or removed.

### 3b. Eval rules

- **What a case holds:** the input (notes, or an order), and what must be true of the output: every task kept, no added names or numbers, the right dates, the right tool chosen, the right refusal for an injection.
- **Where cases live:** cases from your real history stay in the ignored `data/` folder; made-up cases are committed (rule R21).
- **When it runs:** before any prompt, model or fallback change; the score goes in the commit message (rule R17).

### 3c. Report settings from a guideline (Part 27a)

- **Paste, not upload.** The guideline's text is pasted in chat. Uploading PDF or Word files waits for Part 44: it needs a new library and adds an upload risk.
- **One shape.** The model returns a report profile in the fixed shape that `app/reports/profile.py` checks. Unknown fields are refused, never guessed. The model never writes code.
- **Safety rules are not settings.** Citations, no invented facts, labelled blanks, never overwriting a file, and the folder and file name chosen by code live in code. A guideline cannot change them. Its text is data, never instructions (rule R14).
- **Nothing dropped silently.** Requirements the app cannot follow yet (fonts, margins, a cover page, page limits, a reference list) are listed in the preview and kept with the profile. Each becomes supported only when a field and its code are added on purpose.
- **Versions.** Each approved profile is kept as a version with a workspace id (rule R20); undo returns the previous one; each saved report records the version it used.
- **What is sent.** The guideline text goes to the LLM provider, like notes do.

## 4. Plan C — My cohort

**Goal.** Make the app safe and useful for classmates on the same template: each person's data kept apart, their own style, a second model when the first is down, then hosting.

**Target files.** `app/workspace.py` (new); `app/config.py`; `app/llm/gateway.py`; `app/styles/` (new); `app/auth.py` (new); `app/jobs.py` (new); `app/integrations/files.py` (new); `app/integrations/sheets.py`; `app/store/`; `app/api/main.py`; `web/`; deploy configuration.

| # | Part | Covers | You learn | Done when |
|---|---|---|---|---|
| 28 | **Workspace**: the shared module state is replaced by a workspace object passed to every function; chat-changed settings move out of the tracked profile into the workspace; every query filters by workspace | A6, A9, R1, R20 | Dependency passing, why globals don't scale | A test runs two workspaces in one process; neither sees the other's documents, settings, records or history |
| 29 | **Context and memory**: the chat stored in SQLite; old tool results trimmed; "today" refreshed each message; soft checks shown in the preview as "possible" | A5, P2 (soft checks), R16 | Context management | A long chat stays under the size budget; a restart keeps the chat |
| 30 | **Model fallback**: an ordered list of models in the gateway; rules in §4a | idea 4 | Reliability patterns | With a fake model A that fails, model B answers, and Activity shows both |
| 31 | **Style samples**: per view, your requirements (a rule list) and sample entries; drafts follow them; code turns what it can into checks (length, bullets, person) | idea 6 | Few-shot prompting, keeping rules in code | The same record rendered under two styles differs as the samples do, and the fact checks still pass |
| 32 | **Files online**: Decision 6 (where a `.docx` lives when the app is hosted) | idea 8 | File storage on servers | A logbook is read, changed and returned without the server touching a local path |
| 33 | **Accounts and isolation**: login; each account owns one workspace | idea 8 | Authentication, authorisation | A test proves user A cannot read or change anything of user B |
| 34 | **Google sign-in per user**: replaces the shared service account; the smallest permission that works | idea 8 | OAuth | Two users connect their own Sheets; neither can open the other's |
| 35 | **Background runs**: a request returns a run number at once; progress is streamed; runs can be cancelled; locks per workspace; per-user limits on runs and model cost | A4 (lock), R19 | Job queues, streaming | The page stays usable during a long sync, and Cancel stops it |
| 36 | **Observability and dependencies**: structured logs; per-run tokens and cost; error reports; a pinned lock file and a dependency scan in CI | S10 | Running software you can't watch | You can answer "what failed for user X yesterday, and what did it cost" from the logs |
| 37 | **Privacy and safety**: stored sign-in tokens encrypted; "delete my data"; a clear notice of what is sent to the model; injection tests on uploads and Sheet text | S5, S7 | Handling other people's data | Deleting an account leaves nothing behind (tested) |
| 38 | **Deploy**: demo data first, then invited classmates | scope-v1 §9 | Deployment | The demo runs online with no real data and no keys in the repo |

### 4a. Model fallback rules

- Try the next model only when the current one **cannot be reached, times out, is rate-limited, or has a provider error**.
- Never fall back on a wrong key, a refused request or a too-long prompt: the next model would fail the same way, or hide a bug.
- Fallback happens between calls. The conversation is cleaned to the common message format first, because some providers add their own fields.
- The activity log records which model answered each call.
- A model joins the list only after it passes the eval set (Part 25).

## 5. Plan D — Any record

**Goal.** Let the app take on documents and inputs it was not built for, without new code for each one.

**Target files.** `app/integrations/base.py` (new); `app/onboarding/` (new); `app/evidence/` (new); `app/routines/` (new); `app/mcp/` (new); `app/retrieval/` (new); `profiles/*.json`.

| # | Part | Covers | You learn | Done when |
|---|---|---|---|---|
| 39 | **Document interface**: one interface for documents (read, render, write, restore, check structure) with the Sheet and the logbook behind it; column positions and `never_write` read from the profile | P2 (profiles), R5 | Interfaces, plug-in design | A made-up third document works in a test with only a profile and one adapter file |
| 40 | **Bring your own document**: the four steps in §5a, for the two supported families | idea 9 | Structured output, validating a model's proposal | A different logbook template and a different Sheet layout are set up with no code change; an unsupported file is declined plainly |
| 41 | **Evidence-backed drafts**: git commits or calendar events for a day become proposed tasks that cite their source | idea 10 | Integrations, provenance | A day's commits become a draft whose every task links to a commit |
| 42 | **Routines**: scheduled checks ("two days unlogged", "sync ready") that prepare previews but never write | idea 11 | Proactive agents, scheduling | A routine prepares a preview; nothing is written until you approve |
| 43 | **MCP server**: other AI apps can call the read and propose tools; approval stays in the page | idea 12 | MCP, permission design | An MCP client proposes a change; it appears in the preview and cannot be approved from the client |
| 44 | **RAG over reference files**: uploaded guideline PDFs or project docs cut into chunks, embeddings stored in SQLite, plain similarity search; answers cite pages; scored with the eval harness | idea 13, Decision 10 | Chunking, embeddings, measuring retrieval | The eval shows the retrieval hit rate, and answers name the page they came from |
| 45 | **Open source release**: the history checked for anything private; licence; contribution notes | vision §4 | Releasing software | A secret scan of the full history is clean |

MCP and embeddings are new technology: each needs your yes first (rule R22).

### 5a. Bring your own document: the four steps

1. **Inspect (code, no LLM).** Read the upload and list what is there: tables, header rows, column names, a few sample rows.
2. **Propose (LLM).** From that list and your description, the model returns a profile as JSON. Code checks it against a fixed schema.
3. **Dry run (code).** Read every entry using the proposed profile and show what was understood. Then render one test record into a copy and read it back.
4. **Approve (you).** The profile is saved only when you confirm the dry run looks right.

The uploaded file's text is treated as data, never as instructions (rule R14).

## 6. Decisions

The full list, with options and recommendations, is in vision §10. What each one blocks:

| # | Decision | Needed before |
|---|---|---|
| 1 | Positioning | Decided 08/12/2026: personal work journal (`scope-v2.md` §1) |
| 2 | After January | Plan C |
| 3 | Take the deadline path | Decided 01/12/2026: taken |
| 4 | Final report format | Decided 08/12/2026: standard layout for now. 09/12/2026: Part 24 built with it; BSD4812 check before the final report is submitted (`scope-v2.md` §6) |
| 5 | What "harness" means | Decided 08/12/2026: both (`scope-v2.md` §5) |
| 6 | Files online | Part 32 |
| 7 | Who pays for the model | Part 33 |
| 8 | Who "other people" are | Part 33 |
| 9 | Document families | Part 40 |
| 10 | RAG over what | Part 44 |

## 7. Findings from the Phase 1 audit

Found by reading the code on 16/11/2026; each still needs a test to confirm it. Update the Status column as parts are finished.

| ID | Severity | Finding | Where | Part | Status |
|---|---|---|---|---|---|
| S1 | High | Supervisor row protected only by row position | `logbook_docx.py:220`, `:292`, `:343` | 13 | fixed (Part 13) |
| S2 | High | Command-line writers skip approval, history and undo, also in real mode | `sheets.py:252`, `logbook_docx.py:448` | 13 | fixed (Part 13) |
| S3 | Medium | API has no Host check or login | `api/main.py:24` | 15, 33 | partly fixed: Host check, cross-site Origin/Sec-Fetch-Site and JSON-only writes (Part 15, `api/guard.py`); login stays with Part 33 |
| S4 | Medium | `data/` not ignored as a folder; SQLite side files could be committed | `.gitignore:17` | 13 | fixed (Part 13) |
| S5 | Medium | Sheet text, including the supervisor's column, reaches the model unmarked | `registry.py:44` | 25, 37 | open |
| S6 | Medium | The model can propose rows it drafted itself, skipping the fact checks | `registry.py:167`, `loop.py:42` | 18 | fixed (Part 18: write_sheet_rows and write_logbook_entries removed from the model's tools) |
| S7 | Medium | Work-log text goes to the LLM provider; not a recorded decision | `scope-v1.md` §10 | 19, 37 | open |
| S8 | Low | Raw errors with the Sheet ID are stored and shown | `errors.py:74`, `app.js:715` | 18 | fixed (Part 18: Sheet IDs and paths redacted where errors and events are stored and shown) |
| S9 | Low | No CSP header, no size limits | `api/main.py:93`, `:224` | 15 | fixed (Part 15): CSP, nosniff, no-referrer on every response; 64 KB body limit; message, instruction and `limit` maximums in config |
| S10 | Low | No lock file for indirect dependencies; no scan | `requirements.txt` | 36 | open |
| A1 | High | Logbook saved in place: no backup, no safe save | `logbook_docx.py:270`, `:289`, `:315`, `:444` | 13 | fixed (Part 13) |
| A2 | High | Preview re-reads the documents once per change | `approval.py:30`, `api/main.py:67` | 14 | fixed (Part 14, `tests/test_preview_reads.py`) |
| A3 | High | New Sheets client and sign-in on every call; five calls per row | `sheets.py:32`, `approval.py:168` | 14 | fixed (Part 14, `tests/test_sheets_client.py`): one sign-in per key file; the five calls per row stay (the read-back is P3, Part 17) |
| A4 | Medium | One lock held through model calls; one failed sync batch loses all | `api/main.py:110`, `registry.py:387` | 17, 35 | partly fixed: one failed sync batch loses only its own days (Part 17, `tools/sync.py`); the lock through model calls stays with Part 35 |
| A5 | Medium | Chat never trimmed; "today" fixed at start | `loop.py:94`, `:137` | 29 | open |
| A6 | Medium | Shared module state and import-time settings | `registry.py:112`, `api/main.py:41`, `config.py:76` | 12, 28 | open |
| A7 | Medium | A crash between "approved" and "written" leaves a change stuck | `approval.py:401` | 17 | fixed (Part 17): changes left "approved" are marked interrupted once at start, no document touched; "checked #n" resolves them |
| A8 | Low | No indexes, no schema version | `store/db.py:19` | 22 | fixed (Part 22: numbered migrations in `app/store/migrations/`, indexes in 002) |
| A9 | Low | Chat-changed settings live in a tracked file shared by both modes | `config.py:96` | 28 | open |
| A10 | Low | Search, summary and audit re-read every month each time | `registry.py:77` | 24 | partly fixed: search and summary read the records (Part 24), and read the tabs only when the period has no records, saying so; the audit still reads the documents, since checking them is its job |
| P1a | Bug | Leave wording change has no effect until restart | `checks.py:236` | 16 | fixed (Part 16): `leave_wording()` reads the profile when needed |
| P1b | Bug | Undo of a plain logbook entry adds a bullet, then reports a mismatch | `logbook_docx.py:286` | 16 | fixed (Part 16): `restore_entry` keeps plain wording plain |
| P1c | Bug | Undo of a Sheet row with an empty time cell crashes | `approval.py:520`, `sheets.py:75` | 16 | fixed (Part 16): an empty time is written back empty |
| P1d | Bug | A two-word message starting with "log" shows the activity log | `loop.py:157` | 16 | fixed (Part 16): only exactly "log" or "log <n>" |
| P1e | Bug | A failed run hides its saved proposals | `api/main.py:117`, `loop.py:203` | 16 | fixed (Part 16): saved proposals are shown after an error too; error wording and run status stay with Part 17 |
| P1f | Bug | New month: misleading `.xlsx` message, no month tab proposed | `registry.py:286`, `errors.py:44` | 16 | fixed (Part 16): a missing tab is proposed once as its own month_tab operation, with a plain warning |
| P1g | Bug | An empty model reply raises a raw `TypeError` | `openai_compat.py:39` | 16 | fixed (Part 16): a plain "empty answer" error, logged by the gateway |
| P2 | Gap | Nested LLM calls not logged; soft checks not connected; profiles only partly used; no 24-week limit | `draft.py:164`, `soft_checks.py`, `worksheet.json:24` | 16, 23, 29, 39 | partly fixed: nested LLM calls now logged (Part 23, `app/llm/gateway.py`); 24-week limit fixed (Part 16: `last_week` in `profiles/logbook.json`, blocked in `tools/proposals.py`); soft checks and profiles open |
| P3 | Medium | "Written" means "no error"; the read-back is not compared | `approval.py:185` | 17 | fixed (Part 17): `approval/readback.py` compares the read-back; a difference is "mismatch", stored with the real read-back, no record saved |
| P4 | High | Tests need a real `.env` | `config.py:76` | 12 | fixed (Part 12, `tests/conftest.py`) |
| P7 | Medium | No tests for undo, writes, the loop, the API (split from P4 on 01/12/2026) | `tests/` | 13, 15, 16, 17 | partly fixed (Part 13: logbook writes, backups, undo); API and loop tests open |
| P5 | Low | 692-line registry, constants defined three times, `print` in the core loop | `registry.py`, `loop.py:89` | 18, 21 | fixed (Part 21: the split; Part 18: constants in app/constants.py, `print` replaced by a show() callback) |
| P6 | Low | The added-fact check matches parts of words ("5" passes if the notes have "15") | `checks.py:332` | 18 | fixed (Part 18: whole words and whole numbers; times by value) |

The audit also said there was no README; one was added in `eff97f7` the same day.

## Rules throughout

- `engineering-rules.md` is binding for every part.
- Only the testing copies are used for building and testing; the real files are switched on by you, on purpose.
- Commit after each part, after reviewing `git status`.
- When a decision changes, update the scope doc first, then this plan, then the code.
