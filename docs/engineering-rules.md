# Engineering rules (binding)

Apps built quickly with AI tend to break in the same ways. They work for one person on one machine, then fall apart when a second user, a second document or a second developer arrives. This file lists those problems and the rule that stops each one.

Several were already found in V1. IDs such as A6 point to the findings table in `plan-v2.md` §7.

**These rules are strict.** A part is not done if it breaks one. If a rule gets in the way, stop and ask; do not work around it. A rule changes only by editing this file first.

## Structure

| # | The problem | The rule | How it is checked |
|---|---|---|---|
| R1 | **Hidden shared state.** Values kept in module-level variables (the current run, the one chat, the loaded profile). Fine for one user, wrong answers for two. Seen in V1: A6. | Nothing at module level changes while the app runs. Everything a request needs (workspace, store, run) is passed in as an argument. | A test runs two workspaces in one process; neither sees the other's data. |
| R2 | **Work done at import time.** Importing a file reads `.env`, opens files or calls the network, so tests and tools need real settings. Seen in V1: P4. | Importing a module only defines things. Settings load in one place, when the app starts. | `pytest` passes in a fresh clone with no `.env`. |
| R3 | **The same fact in several places.** A field list or formula is copied, then one copy is changed. Seen in V1: P5. | Each constant, field list, formula and rule is defined once and imported. | Search for it before adding it; a second copy is rejected in review. |
| R4 | **Files that do everything.** One file collects schemas, tools and whole commands. Seen in V1: P5 (692 lines). | One job per file. When a file passes about 400 lines or gains a third job, split it before adding more. | Each file's first line says what it does in one sentence. |
| R5 | **Hard-wired to one case.** Column letters, week counts and document names sit in the code. Seen in V1: P2. | Core code never names a specific document, column, week or person. That knowledge lives in a profile or an adapter. | A made-up extra document works in a test with only a profile and an adapter. |
| R6 | **Layers mixed together.** Core code prints to the terminal or knows about the web page. Seen in V1: P5. | Page → API → agent → tools → integrations → store. A layer calls only the ones below it. Core code never prints and never knows about HTTP. | Imports point downward only. |
| R7 | **Dead code and stale docs.** Unused functions, unread settings, docstrings about steps long finished. Seen in V1: P2. | Unused code, settings and text are deleted in the same change. Docs change before code. | Every function and profile key has a caller; scope and plan match the code at the end of each part. |

## Correctness

| # | The problem | The rule | How it is checked |
|---|---|---|---|
| R8 | **"It worked when I tried it."** No test, so the next change breaks it unseen. Seen in V1: P4. | No behaviour changes without a test. A bug fix starts with a test that fails. Tests use no network, no keys and no real files. | Tests run on every push. |
| R9 | **Building on known cracks.** New features are stacked on open problems. | No new feature while a High finding in `plan-v2.md` §7 is open. | The Status column of that table. |
| R10 | **Only the happy path.** A timeout or a half-finished batch leaves things in an unknown state. Seen in V1: A4, A7, P3. | Every outside call (model, Google, file) has a time limit, a plain error and a known state after it fails. One failed item never loses the rest of a batch. "Written" is said only after the value is read back and matches. | One test per failure case. |
| R11 | **Errors swallowed.** `except Exception: continue` hides a real failure. Seen in V1: `registry.py` search and summary. | No `except` that hides an error. Catch the specific error, record it, and tell the user. | Search for bare `except Exception`. |
| R12 | **Database changed by hand.** A new column works on one machine and breaks every older file. Seen in V1: A8. | The schema has a version number. Every change is a numbered migration that runs on start. | A test upgrades an old database file. |

## AI-specific

| # | The problem | The rule | How it is checked |
|---|---|---|---|
| R13 | **A prompt used as a lock.** "Do not use this tool" is written in the prompt and nowhere else. Seen in V1: S6. | Safety is enforced by code. A prompt may ask; only code may guarantee. The model is given only the tools it is allowed to use. | A test calls the tool the way a misbehaving model would. |
| R14 | **Model output trusted.** A reply is used without checking, or text from a document is followed as an instruction. Seen in V1: S5. | Everything a model returns is checked against a schema and the rule checks before use. The model produces data (drafts, profiles, choices), never code and never a direct write. Text from documents, Sheets and uploads is data, never instructions. | Injection cases in the eval set. |
| R15 | **Invisible model calls.** Calls made deep inside a tool are not logged, so cost and failures can't be seen. Seen in V1: P2. | Every model call goes through one gateway that records model, tokens, time and outcome. | Activity shows every call; no model client is created outside the gateway. |
| R16 | **Context that only grows.** Every result is kept in the chat until the model refuses the request. Seen in V1: A5. | Every prompt has a size budget. History is trimmed or summarised. Nothing is sent "just in case". | A long-chat test stays under the budget. |
| R17 | **Prompts changed by feel.** A wording change "seems better" and quietly breaks another case. | A prompt, model or fallback change runs the eval set first. The score goes in the commit message. | The eval output. |

## Scale

| # | The problem | The rule | How it is checked |
|---|---|---|---|
| R18 | **Reading the same thing again and again.** One preview opens the same file sixty times. Seen in V1: A2, A3, A10. | One read per document per request. Clients and sign-ins are built once and reused. | A test counts the reads. |
| R19 | **Long work inside one request, one lock for everything.** The page waits minutes and nobody else can do anything. Seen in V1: A4. | Work that takes more than a few seconds runs as a background job with progress and cancel (from Part 35). Locks are per workspace, never global. | The page stays usable during a long sync. |
| R20 | **Multi-user added last.** Data is stored without an owner, then every query has to be rewritten. Seen in V1: A6. | From Part 22 on, every new table, file and setting carries a workspace id, even while there is only one workspace. From Part 28 on, every query filters by it. | A test proves user A cannot read user B. |
| R21 | **Secrets and private data leaking.** Keys, IDs or record text end up in git, in error messages or in logs. Seen in V1: S4, S8. | No keys, IDs, folder paths or record text in git, URLs, shown errors or shared logs. Tests use made-up data. | A secret scan in CI; `git status` reviewed before every commit. |

## Process

| # | The problem | The rule | How it is checked |
|---|---|---|---|
| R22 | **Adding technology because it is popular.** A framework or database arrives before the need does. | A new library, framework or service needs three things: a need that exists now, the simpler way tried or ruled out with a reason, and your yes. It is then written in the scope doc. | The scope doc lists it with its reason. |
| R23 | **Big changes in one go.** A thousand-line change that nobody can review. | One part at a time, small enough to review in one sitting, ending with its "Done when" check and a commit. | The plan's parts table. |
| R24 | **Code the owner cannot explain.** The app grows faster than your understanding of it, until nobody can fix it. | You can explain every finished part in your own words. If not, it is simplified or explained before the next part starts. | You say what the part does before the commit. |

## Done means

A part is done only when all six are true:

1. Its "Done when" check passes.
2. `pytest` passes in a fresh clone.
3. No rule above is broken.
4. Scope, plan and README match the code.
5. `git status` was reviewed and nothing private is staged.
6. You can explain what was built.
