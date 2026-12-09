# Vision — where doc-agent is going

Written 30/11/2026, after the Phase 1 audit. This is the long-range design: what the project is, why, and the order of the big pieces. `plan-v2.md` turns it into parts; `engineering-rules.md` says how every part is built.

This is a personal side project. The aim is to build what is useful to me and to learn as much as possible from building it, not to compete with products. Every plan below has to pass both tests: is it useful, and what do I learn from it.

## 1. Positioning

**A personal work journal agent.** You say what happened once, in rough notes. The agent turns that into every official record that needs it, in each record's own format, without adding facts, and nothing is written until you approve it.

Today it fills two documents: a company work log (Google Sheet) and a university logbook (.docx). Those are the first two outputs, not the definition of the project.

## 2. The fact that shapes the plan

The internship runs 24 weeks, from Monday 17/08/2026 to Friday 29/01/2027. On 30/11/2026 it is Week 16, so 9 weeks are left, including this one.

After that, the project's only user no longer needs the logbook. So the design has to answer two questions:

- **Before January:** what gives the most value in the time left? (Answer: the final internship report, drafted from 24 weeks of records.)
- **After January:** what is the project for? (Options in §10, Decision 2.)

## 3. What the project really is

Three things already make this system different from most AI writing tools:

1. **It writes into the real document,** in that document's required format, not into a chat box.
2. **Nothing is written without a preview and your approval,** and a written change can be undone.
3. **Code checks the facts; the model only chooses the words.**

Together that is a **trustworthy write agent**. As models improve, drafting text becomes cheap and common. What stays valuable is the trust layer around it, the measurements that prove it works, and your own record data. That is where the effort goes.

## 4. Six ways to look at it

| Angle | What it shows |
|---|---|
| Me, now | 9 weeks of real use left, then a final internship report to write from 24 weeks of logs. |
| My cohort and the next intake | Same logbook template, so zero setup. The best first "other people". |
| Working life | Daily reports, timesheets, review notes, CV updates: the same pattern, so the tool outlives the internship. |
| AI engineering | Each skill worth learning has a natural home here: harness, evals, memory, guardrails, model routing, retrieval, MCP. |
| Portfolio | An approval-gated agent measured by evals on real use is rarer than another chatbot. |
| Where AI is going | Build the parts that get better when the model gets better, and keep the parts that must not change in code. |

### The AI view in one table

| Gets better on its own as models improve | Must stay in code, whatever the model |
|---|---|
| Understanding rough notes | What counts as a fact (the record) |
| Wording and style | Which documents may be written, and where |
| Choosing the right tool | The approval gate and undo |
| Summaries and reports | The checks that catch added facts |
| Following a style sample | The evals that prove a new model is not worse |

So the design keeps the model swappable (one gateway, any provider) and puts the effort in the right-hand column.

## 5. The backbone: record once, render anywhere

**Today:** the Sheet is the master, and the logbook is made by an LLM rewriting the Sheet. That is one sync path between two documents. Five documents would need many paths, each with its own rewrite and its own bugs.

**Proposed:** the app keeps its own **record** for each day. Each document becomes a **view** of that record.

```
rough notes / evidence
        │  (draft, check, approve)
        ▼
     RECORD  ── the facts of the day, with where each came from
        │  (render, check against the record, approve)
        ├──► Company Sheet row
        ├──► University logbook entry
        ├──► Weekly / monthly summary
        ├──► Final internship report
        └──► CV bullets, later anything else
```

### What a record holds

| Field | Meaning |
|---|---|
| workspace | Whose record it is (one workspace for now; see rule R20) |
| day | The date |
| mode, times | WFO / WFH / Leave… and clock-in, clock-out, break |
| tasks | A list; each task has its text, the project or client if the notes name one, and its origin |
| challenges, learnings, next steps | Each marked as *from the notes* or *suggested and approved* |
| source notes | Your words, exactly as written |
| origin | How it got here: log update, import from the Sheet, or a hand edit found by the audit |
| history | Every earlier version, linked to the operation that changed it, so undo can restore it |

### Rules for the record

- A fact enters the record only from your notes, an approved suggestion, or an import you approved. The model never adds to it on its own.
- A view may reword a record, but its checks compare the view's text with the record's facts.
- If you edit a document by hand (the supervisor sees the Sheet, so this will happen), the audit finds the difference and offers two fixes: update the record from the document, or re-render the document from the record. You choose.
- The record is the master. The Sheet stops being the master after a one-time, approved import of every past day.

### Why this is the right backbone

- A new document is one more view, not a new sync.
- A style sample applies to one view.
- Search, reports and evals read one place.
- The "no invented facts" guarantee becomes one check (view against record) instead of one check per document pair.

## 6. Ideas, ranked

| # | Idea | What I get | What I learn | Size | Plan |
|---|---|---|---|---|---|
| 1 | Record store | The backbone above | Data modelling, one source of truth, migrations | Medium | B |
| 2 | One model gateway | Every model call logged with tokens and cost; a place for fallback later | Why one door matters | Small | B |
| 3 | Reports from the record | Weekly, monthly and final-report drafts, every point citing its dates | Long documents, retrieval where it earns its place, checking citations | Medium | B |
| 4 | Eval set from real use | My notes and the text I approved become test cases that score any model | Evals, the most valuable AI engineering skill | Small | B |
| 5 | Learn from my edits | The agent notices patterns ("you always remove 'successfully'") and proposes a style rule I approve | Memory done safely | Small | B |
| 6 | Style samples and requirements | Each view follows sample entries I give | Few-shot prompting, turning style into checks | Medium | C |
| 7 | Model fallback | Model B answers when model A is down | Reliability patterns | Small | C |
| 8 | Hosted, for my cohort | Classmates use it with the same template | Accounts, isolation, OAuth, deployment | Large | C |
| 9 | Bring your own document | Upload a template; the LLM proposes a profile; code tests it; I approve | Structured output, validating a model's proposal | Large | D |
| 10 | Evidence-backed drafts | Git commits or calendar events for the day become proposed tasks that cite them | Tool integration, provenance | Medium | D |
| 11 | Routines | "Two days are unlogged; sync and audit are ready for review" on Fridays | Proactive agents, scheduling | Small | D |
| 12 | MCP server | Other AI apps can read and propose; approval stays in my page | MCP, permission design | Small | D |
| 13 | RAG over reference files | Answers and reports that also use guideline PDFs or project docs, with page citations | Chunking, embeddings, measuring retrieval | Medium | D |
| 14 | Report settings from a guideline | I paste a report guideline in chat; the model fills the report settings' fixed fields; code checks them; I approve. Rules the app can't follow yet are listed, not dropped (added 09/12/2026) | Structured output against a schema, keeping safety rules out of reach of settings | Small | B |

### Not pursuing, and why

- **Fine-tuning:** too little data and no need; prompts, samples and evals do the job.
- **Multi-agent or LangGraph:** the flow is a straight line (draft → check → approve → write). Only worth it as a weekend experiment, never as the main path.
- **A universal "any format" filler:** that space is crowded and brittle. "Bring your own document" stays limited to supported families.
- **A vector database:** not until a measurement shows SQLite is too slow (rule R22).

## 7. The four plans

| Plan | Name | When | Contains | Done when |
|---|---|---|---|---|
| A | Trustworthy | Now | The audit fixes (was "Phase 2") | Every High finding is fixed |
| B | My internship, handled | To end of January 2027 | Record store, gateway, reports, evals, render from the record, learn from edits, report settings from a guideline | My final report is drafted from my records, every point citing its dates |
| C | My cohort | From February 2027 | Workspaces, memory, fallback, style samples, hosting, accounts | A classmate logs a week without my help |
| D | Any record | Later | Bring your own document, evidence, routines, MCP, RAG, open source | A different document type is set up with no code change |

Plans run in order, with one allowed overlap (§9). Each plan's parts are in `plan-v2.md`.

### What each plan teaches

| Plan | Main things I learn |
|---|---|
| A | Testing, defensive code, safe file writes, web security basics, CI |
| B | Data modelling, migrations, the gateway pattern, evals, long-document generation, safe memory |
| C | Context management, reliability, few-shot style, authentication, OAuth, background jobs, deployment |
| D | Structured output at scale, integrations, scheduling, MCP, retrieval and embeddings |

## 8. How it lands on the current system

**Stays as it is:** the approval gate (`decide()`), the rule checks, the activity log, undo, the profiles, the two document adapters, and the preview page.

| Area | Change |
|---|---|
| Store (`app/store/`) | Gets a schema version and migrations, then a `records` table and a `record_versions` table beside `operations`. Records are filled when a change is approved; each proposal already carries its source notes. A one-time, approved import fills the past from the Sheet. |
| Model (`app/llm/`) | One gateway that every call goes through, including the calls inside tools that are not logged today. The draft from before a refine is kept instead of overwritten, so the eval data is complete. |
| Tools (`app/tools/`) | The 692-line registry is split into one file per command first (rule R4). Later, `log_update` proposes a record and renders the document changes from it, and `sync` becomes "render the views that are missing". |
| Reports (new) | A new kind of output: a generated `.docx` report, previewed like any change. Each point cites dates; code checks that the cited dates exist and that names and numbers in the point appear in those records. |
| Validation (`app/validation/`) | The audit compares each document with the record, instead of the two documents with each other. |
| Evals (new) | Cases built from the history: my notes in, the text I approved out. Real cases stay in the ignored `data/` folder; made-up demo cases are committed (rule R21). |

### A useful fact for evals

The history database already keeps, for every approved change, my notes and the text that was finally written. So if I keep logging through the app until January, the eval data collects itself. The one thing lost today is the draft from before a refine, which is overwritten; Plan B's gateway part fixes that early.

## 9. The deadline path

All of Plan A and Plan B does not fit in 9 weeks at one part a week. The shortest safe path to the final-report feature is:

1. **Plan A, Parts 12–14.** These close every High finding, so rule R9 allows new features after them.
2. **Plan B, Parts 20–24.** Scope, split the tools, record store, gateway, reports.
3. **The rest of Plan A (Parts 15–19)** follows, before Plan C starts.

That is 8 parts in 9 weeks, which is tight. If it slips, the fallback for my own report is the existing `summarize` tool run month by month, which already cites dates.

**Decided 01/12/2026: the deadline path is taken** (Decision 3).

## 10. Decisions

| # | Decision | Options | My recommendation | Needed before |
|---|---|---|---|---|
| 1 | Positioning | Personal work journal / a filler for any document / a trust layer other developers reuse | **Decided 08/12/2026: personal work journal** | Part 20 |
| 2 | After January | My cohort and the next intake / my own journal at a job / portfolio only | Cohort first; it needs no new template | Plan C |
| 3 | The deadline path | Take it (§9) / finish all of Plan A first | **Decided 01/12/2026: take it** | Part 15 |
| 4 | Final report format | Which sections, length and citation style the university expects | **Decided 08/12/2026: a standard layout for now** (`scope-v2.md` §6). 09/12/2026: Part 24 built with it; check the BSD4812 guidelines before the final report is submitted | Part 24 |
| 5 | "Harness" | Agent harness / eval harness / both | **Decided 08/12/2026: both** | Part 23 |
| 6 | Files online | Upload and download / a cloud drive / Google Docs only | Each user's own Google Drive | Plan C |
| 7 | Who pays for the model | Each user's own key / one shared key with limits | Each user's own key | Plan C |
| 8 | Who "other people" are | Invited classmates / open sign-up | Invited; open sign-up brings Google's app review | Plan C |
| 9 | Document families for "bring your own" | `.docx` with repeating tables, Sheets or `.xlsx` with day rows / others | Those two | Plan D |
| 10 | RAG over what | My records only / reference files too | Records in Plan B, reference files in Plan D | Plan D |

## 11. Principles for the long run

- **The model is replaceable; the record, the checks and the evals are not.**
- **Every new capability arrives as a view, a check or a tool,** never as a special case in the core (rule R5).
- **Measure before and after** any prompt or model change (rule R17).
- **Other people's data is a liability before it is a feature:** keep as little of it on my server as possible, and keep each person's files in their own Drive.
- **I can explain every part I build** (rule R24). If the project grows faster than my understanding, it slows down.
