"""The web API: the browser talks to the agent through these endpoints.

It only calls the same code the terminal uses (handle_message, decide, undo);
it never writes to the documents by itself.

Run with: python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
"""

import logging
import threading
from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import config
from app.agent.approval.decision import decide, needs_choice
from app.agent.approval.operations import pending_ops
from app.agent.approval.preview import first_draft, preview_data
from app.agent.approval.refine import refine_ops
from app.agent.approval.undo import mark_checked
from app.agent.loop import Session, drop, handle_message, tell_agent, undo_targets
from app.agent.snapshot import Snapshot
from app.api.guard import SECURITY_HEADERS, Guard
from app.errors import explain, without_paths
from app.store.db import Store

@asynccontextmanager
async def lifespan(app):
    """At server start: changes left "approved" by a crash are marked interrupted,
    once. Only the database changes; the documents are not read or written."""
    Store().mark_interrupted()
    yield


app = FastAPI(title="Document Assistant Agent", lifespan=lifespan)
# Every request passes the guard first: Host, cross-site and JSON checks (Part 15).
app.add_middleware(Guard)

# The page asks /api/progress every second while the agent works; keep those
# requests out of the server's terminal log so the real ones stay readable.
logging.getLogger("uvicorn.access").addFilter(
    lambda record: "/api/progress" not in record.getMessage())


@app.exception_handler(Exception)
def unexpected_error(request, error):
    """Any error no endpoint caught: send the plain reason as JSON (the page shows
    it) instead of a bare "500 Internal Server Error". The full error stays in the
    server's terminal. This answer is made outside the guard, so it adds the
    security headers itself."""
    logging.getLogger("uvicorn.error").exception("Unexpected error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": without_paths(explain(error))},
                        headers=SECURITY_HEADERS)


@app.exception_handler(RequestValidationError)
def bad_request_fields(request, error):
    """A request whose fields are wrong (missing, wrong type, too long): one plain
    sentence per problem, without the internal details FastAPI would list."""
    problems = []
    for item in error.errors():
        field = ".".join(str(part) for part in item.get("loc", ())[1:]) or "request"
        problems.append(f"{field}: {item.get('msg', 'not valid')}")
    return JSONResponse(status_code=422, content={"detail": "; ".join(problems)})

# One chat for the one local user, made on the first message (like the terminal's).
state = {"session": None}
# One request at a time: the session and the documents are shared, so a double
# click must not run two orders at once.
lock = threading.Lock()

# Reading the history (Activity, preview, progress) does not wait for that lock, so
# the page stays usable while the agent works. It has its own connection and its
# own short lock, because one connection must not be used by two threads at once.
read_lock = threading.Lock()
read_state = {"store": None}


@contextmanager
def reading():
    with read_lock:
        if read_state["store"] is None:
            read_state["store"] = Store()
        yield read_state["store"]


def get_session():
    if state["session"] is None:
        state["session"] = Session(show=drop)  # the steps are already events
    return state["session"]


def proposals(store, run_id):
    """The changes of a run that wait for approval: what each would change (the same
    data the terminal preview prints), its issues, and which extra choice it needs
    ("conflict", "scope" or None). Nothing is written. Each document is read once
    for the whole preview (one Snapshot), not once per change."""
    snapshot = Snapshot()
    return [{"id": op["id"], "kind": op["kind"], "target": op["target"],
             "issues": op["issues"], "needs": needs_choice(op),
             "apply_to": op["proposal"].get("apply_to"),
             "first_draft": first_draft(op), **preview_data(op, snapshot)}
            for op in pending_ops(store, run_id)]


def waiting_run(store):
    """The newest run with changes nobody approved or rejected yet (None if none).
    Read from the database, not from memory, so a server restart or a closed
    terminal never leaves changes waiting unseen."""
    runs = store.waiting_runs()
    return runs[0] if runs else None


def refuse_if_waiting(session):
    """Same rule as the terminal: decide on a preview before the next order."""
    waiting = waiting_run(session.store)
    if waiting is not None:
        raise HTTPException(409, f"Run {waiting} has changes waiting for approval. "
                                 f"Approve or reject them first.")


class ChatRequest(BaseModel):
    """What the browser sends: {"text": "..."}. FastAPI checks it is there and not
    longer than config.MAX_MESSAGE_CHARS."""
    text: str = Field(max_length=config.MAX_MESSAGE_CHARS)


@app.get("/api/health")
def health():
    """A quick check that the server is running, which model it will use, and which
    logbook file it writes to (the file name only: no Sheet ID, no folder path)."""
    return {"status": "ok", "provider": config.LLM_PROVIDER, "model": config.LLM_MODEL,
            "files_mode": config.FILES_MODE, "logbook_file": config.LOGBOOK_PATH.name}


@app.post("/api/chat")
def chat(request: ChatRequest):
    """Send one message to the agent. Returns its answer and any proposed changes.
    Proposed changes are only saved for approval; nothing is written here."""
    with lock:
        session = get_session()
        refuse_if_waiting(session)
        try:
            reply = handle_message(session, request.text)
        except ValueError as error:  # e.g. an empty message
            raise HTTPException(400, str(error))
        # Also after an error: changes a tool saved before the failure must be shown,
        # or they wait unseen and block the next message (P1e)
        waiting_ops = (proposals(session.store, reply["run_id"])
                       if reply["kind"] in ("answer", "error") else [])
        if waiting_ops:  # the same activity-log event the terminal records
            session.recorder(reply["run_id"])("preview", {"operations": [o["id"] for o in waiting_ops]})
        outcome = session.store.run_outcome(reply["run_id"]) if reply["kind"] == "error" else {}
        return {**reply, **outcome, "proposals": waiting_ops}


@app.get("/api/runs/{run_id}/proposals")
def run_proposals(run_id: int):
    """Show a run's changes that wait for approval again (e.g. after a page reload)."""
    with reading() as store:
        return {"run_id": run_id, "proposals": proposals(store, run_id)}


class RefineRequest(BaseModel):
    """Which waiting drafts to rewrite, and how: like "r 128 make it shorter"."""
    ids: list[int]
    instruction: str = Field(max_length=config.MAX_INSTRUCTION_CHARS)


@app.post("/api/runs/{run_id}/refine")
def run_refine(run_id: int, request: RefineRequest):
    """Rewrite waiting drafts (same code as "r <n> <change>" in the terminal).
    Nothing is written: the drafts stay waiting for approval, with fresh checks.
    Returns each draft before and now, plus the updated preview."""
    if not request.instruction.strip():
        raise HTTPException(400, "Say what to change, e.g. 'make it shorter'.")
    with lock:
        session = get_session()
        try:
            items = refine_ops(session.store, run_id, request.ids, request.instruction,
                               session.recorder(run_id),
                               session.llm.for_run(session.store, run_id))
        except ValueError as error:  # e.g. a number not in the preview
            raise HTTPException(400, str(error))
        return {"run_id": run_id, "refined": items,
                "proposals": proposals(session.store, run_id)}


class DecideRequest(BaseModel):
    """The user's decision on a preview.
    approved: the change numbers to write; the rest are rejected ([] = reject all).
    choices:  {"<number>": answer} for changes that need one:
              "overwrite" / "append" / "skip" for a date that already has content,
              "future" / "all" for a format change (new entries only / also existing)."""
    approved: list[int] = []
    choices: dict[str, str] = {}
    omit: dict[str, list[str]] = {}  # {"<number>": ["learnings"]}: unticked suggestions


@app.post("/api/runs/{run_id}/decide")
def run_decide(run_id: int, request: DecideRequest):
    """Approve or reject a run's proposed changes. The writing is done by decide(),
    the same code the terminal uses: it checks everything first, so a bad request
    writes nothing."""
    with lock:
        session = get_session()
        if not pending_ops(session.store, run_id):
            raise HTTPException(404, f"Run {run_id} has no changes waiting for approval.")
        record = session.recorder(run_id)
        try:
            results = decide(session.store, run_id, request.approved, request.choices,
                             record, answer="(browser)", omit=request.omit)
        except ValueError as error:  # e.g. a number not in the preview, a missing choice
            raise HTTPException(400, str(error))
        tell_agent(session.messages, results)  # so the agent knows what was written
        return {"run_id": run_id, "results": results, "next_waiting": waiting_run(session.store)}


@app.get("/api/undo/preview")
def undo_preview():
    """Which changes a plain "undo" would put back, so the page can list them and ask
    before undoing. Uses the same rule as the terminal's "undo" (undo_targets)."""
    with reading() as store:
        ops = [store.operation(op_id) for op_id in undo_targets("undo", store)]
        return {"operations": [{k: op[k] for k in ("id", "run_id", "kind", "target")}
                               for op in ops if op]}


class UndoRequest(BaseModel):
    """ids: the change numbers to undo; [] = the last approved changes (like "undo")."""
    ids: list[int] = []


@app.post("/api/undo")
def undo_changes(request: UndoRequest):
    """Put written changes back to their old values. Goes through handle_message,
    exactly like typing "undo" or "undo 3,5" in the terminal, with the same safety
    checks (e.g. no undo if the document was changed after the write)."""
    text = "undo " + ",".join(map(str, request.ids)) if request.ids else "undo"
    with lock:
        session = get_session()
        refuse_if_waiting(session)
        reply = handle_message(session, text)
        return {"run_id": reply["run_id"], "results": reply["text"].splitlines()}


@app.post("/api/operations/{op_id}/checked")
def operation_checked(op_id: int):
    """The user checked an interrupted change by hand (same as "checked #n" in the
    chat). Marks it "checked"; touches no document and no record."""
    with lock:
        session = get_session()
        op = session.store.operation(op_id)
        if op is None:
            raise HTTPException(404, f"There is no operation #{op_id}.")
        return {"result": mark_checked(session.store, op_id, session.recorder(op["run_id"]))}


@app.get("/api/progress")
def progress():
    """What the newest run has done so far, for the live steps while the agent works."""
    with reading() as store:
        run_id = store.last_run_id()
        events = store.events(run_id) if run_id else []
    steps = [{"at": e["at"], "kind": e["kind"], "name": e["data"].get("name")}
             for e in events if e["kind"] in ("tool_call", "tool_result", "llm_call", "error")]
    return {"run_id": run_id, "steps": steps}


@app.get("/api/runs")
def runs(limit: int = Query(20, ge=1, le=config.RUNS_LIMIT_MAX)):
    """The newest runs for the activity panel, with how many changes are in each status."""
    with reading() as store:
        return {"runs": store.recent_runs(limit), "waiting_run": waiting_run(store)}


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: int):
    """One run's activity log: every event (message, LLM call, tool call and result,
    preview, decision, write, undo, error) in order, as stored in SQLite, and every
    model call of the run with its tokens and time (the call log)."""
    with reading() as store:
        return {"run_id": run_id, "events": store.events(run_id),
                "llm_calls": store.llm_calls(run_id),
                "operations": [{**{k: op[k] for k in ("id", "kind", "target", "status", "error")},
                                "first_draft": first_draft(op)}
                               for op in store.operations(run_id)]}


# The page itself (web/index.html, app.js, style.css) at http://127.0.0.1:8000/.
# Mounted last, so the /api/... routes above are matched first.
app.mount("/", StaticFiles(directory=config.PROJECT_ROOT / "web", html=True), name="web")
