# Document Assistant Agent

A local, single-user chat agent that keeps two internship records in step:

- a **company work log** in Google Sheets (one tab per month, one row per day)
- a **university logbook** in Word (.docx, one table per week)

You type orders in plain words ("log update: today I fixed the OCR bug…", "sync",
"refine 05/11", "audit", "summarize October"). The agent drafts the changes, shows a
preview with old and new values, and writes **only what you approve**. Every write is
stored, so it can be undone.

It is also a learning project: Python, APIs, an LLM tool-calling loop, SQLite and a
small web UI, built one part at a time (see `docs/plan-v1.md`).

## What it does

| Order | What happens |
|---|---|
| Log update | Rough notes for one or more dates → a Sheet row and a logbook entry per day → preview → write |
| Sync | Reads the Sheet → finds days missing in the logbook → drafts them in logbook style, adding week tables when needed |
| Refine | Rewrites a waiting draft or an existing entry ("make it shorter"), showing what changed |
| Audit | Rule-based checks over both documents; the LLM only explains the findings |
| Summarize / Q&A | Read-only: "summarize October", "when did I deploy X?" |
| Undo | Puts written changes back, unless the document changed after the write |

Rules it keeps (full list in `docs/scope-v1.md`):

- No write without a preview and your approval.
- The LLM picks the intent and the wording; code decides the format, dates and where things go.
- No invented facts. The only exception: on the Sheet, Challenges, Learnings and Next Steps
  are always filled, and anything not in your notes is labelled
  **"Suggested, not in your notes"** and can be unticked before writing.
- Week dates are computed from Week 1, never read from header text.
- The supervisor's verify / stamp / comment rows are never written.
- Testing copies by default; the real files only when you switch on purpose.

## Requirements

- Windows, macOS or Linux with **Python 3.13** (built and tested on Windows 11, Python 3.13.7)
- An API key for an **OpenAI-compatible** LLM provider
- A **Google Cloud service account** with the Google Sheets API turned on
- Microsoft Word (or any editor) to look at the logbook; the app writes the .docx itself

## Setup

Commands are for Windows PowerShell; on macOS/Linux use `source .venv/bin/activate`.

```powershell
python -m venv .venv
./.venv/Scripts/Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Then fill in `.env` (it is git-ignored; never commit it):

1. **LLM**: `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`.
   For Gemini the base URL is `https://generativelanguage.googleapis.com/v1beta/openai/`.
2. **Google key**: create a service account, download its JSON key into `secrets/`
   (git-ignored) and set `GOOGLE_SERVICE_ACCOUNT_FILE`. Share each Sheet with the
   service account's email as **Editor**.
3. **Testing copies**: `TEST_SHEET_ID` (the ID or the full link of a Sheet copy) and
   `TEST_LOGBOOK_PATH` (a .docx whose name contains "Testing").
4. Leave `USE_REAL_FILES=no`.

The documents' layout (column names, month tab names, week table rows, font, wording)
lives in `profiles/worksheet.json` and `profiles/logbook.json`. File IDs and paths
never go there; they come from `.env`.

## Run

Check the setup first. It only reads; nothing is written:

```powershell
python -m app.preflight
```

Web UI (chat, preview with approve / reject / refine, activity log, undo):

```powershell
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Run only one of the two at a time, the web UI or the terminal version: each one, when it starts, marks changes left half-written by a crash as "interrupted", and it would also mark a change the other one is writing at that moment.

Keep `--host 127.0.0.1`: never serve it on `0.0.0.0` (the whole network) until Part 33 adds a login. The app refuses any other address in the Host header.

Then open http://127.0.0.1:8000/. The header shows **TESTING** or **REAL**.

Terminal version of the same agent:

```powershell
python -m app.agent.loop
```

Terminal commands besides orders: `log` (the last run's activity), `log 5`, `undo`,
`undo 3,5`, `exit`.

Tests (no API calls, no document files touched):

```powershell
python -m pytest -q
```

## Testing copies and the real files

- `USE_REAL_FILES=no` (default): the `TEST_*` Sheet and logbook, history in `data/agent.db`.
- `USE_REAL_FILES=yes`: the `REAL_*` files, history in `data/agent-real.db`.
  Each mode can have its own key file (`TEST_/REAL_GOOGLE_SERVICE_ACCOUNT_FILE`).

Before switching to the real files: back up the real .docx, run `python -m app.preflight`
and fix anything it reports. The app refuses to start if the two modes point at the
same files, and refuses to write the logbook while it is open in Word.

## Logbook troubleshooting

The app finds a week by its table's position (the 3rd week table is Week 3), so the
preflight lists every week table and checks that each sits in its place. Writes are
blocked until it passes. Common causes:

- **Two tables joined in Word**: Word merges tables with nothing between them. Click in
  the second week's header row and use *Table Layout > Split Table*.
- **A missing or extra week table**: add or remove it in Word so the weeks run 1, 2, 3…
- **Word was open during a write**: Word's save overwrites the app's changes. Close Word
  before writing.
- **A row deleted, added or moved inside a week table**: the app finds each day by its
  row, and the supervisor's row by its words ("Verified by Industry Supervisor"), so a
  moved row blocks every logbook write and undo. Put the rows back in Word: the DATE
  row, Monday to Friday, any weekend rows, then the supervisor's row last.

**Backups.** Before the first logbook change of each approval or undo, the app copies
the logbook into a `doc-agent backups` folder next to it, named with the date and time.
The newest 30 copies of each logbook are kept. To go back, close Word and copy a backup
over the logbook. The activity log shows which backup each approval made.

## Tested with

| Provider | Model | How |
|---|---|---|
| Google Gemini | `gemini-3.6-flash` | OpenAI-compatible endpoint, about 140 runs on testing copies and real files |

Other OpenAI-compatible providers (OpenAI, DeepSeek, Qwen, Grok, Groq) should work by
changing the four `LLM_*` settings, but they have not been tested.

## Project layout

```
app/
  config.py          loads .env and the profiles, picks testing or real files
  preflight.py       read-only setup check
  errors.py          plain error messages
  integrations/      sheets.py, logbook_docx/   (talking to the documents; the logbook
                     folder: layout, settings, files, reader, shape check, writer)
  llm/               the OpenAI-compatible adapter and the drafting prompts
  validation/        rule-based checks and the audit
  tools/             the agent's tools: one file per command, registry.py lists them
                     (each marked "read" or "propose")
  agent/             the tool-calling loop; approval/ (preview, decision, writing, undo,
                     refine, terminal prompts)
  store/             SQLite: runs, events, operations (old values for undo)
  api/               FastAPI for the web UI
web/                 index.html, app.js, style.css (no framework)
profiles/            document layout and style
docs/                idea, scope and build plan
tests/
```

## Privacy

No keys, `.env`, service-account files, databases or real documents are committed:
`.gitignore` blocks `.env`, `secrets/`, `*.db`, `*.docx`, `*.xlsx` and `*.csv`.
The real documents live outside this repo.
