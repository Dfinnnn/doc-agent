"""SQLite store: runs, their event timeline, and the operations (proposed changes).
The tables are made and upgraded by app/store/migrations on start.

One file per mode: data/agent.db for the testing copies, data/agent-real.db for the
real files (ignored by git: they hold before/after values from the records).
"""

import json
import sqlite3
from datetime import datetime

from app import config
from app.errors import redact, redact_data
from app.store import migrations

DB_PATH = config.DB_FILE  # chosen by the files mode in config.py

# Operation statuses, in the order an operation moves through them
PROPOSED, APPROVED, REJECTED, WRITTEN, FAILED, UNDONE = (
    "proposed", "approved", "rejected", "written", "failed", "undone")
# Part 17: honest outcomes that need the user to look
MISMATCH = "mismatch"        # written, but the document reads back differently (undo allowed)
INTERRUPTED = "interrupted"  # the app stopped between approved and written (undo refused)
CHECKED = "checked"          # an interrupted change the user has checked by hand
UNDOABLE_STATUSES = (WRITTEN, MISMATCH)
INTERRUPTED_REASON = ("the app stopped while writing this change, so it may or may not be in "
                      "the document. Check this one in the document, then undo or fix it by "
                      "hand and say 'checked #<n>'.")

JSON_FIELDS = ("data", "proposal", "first_proposal", "issues", "before", "after")


def now():
    return datetime.now().isoformat(timespec="seconds")


def to_dict(row):
    """A database row -> dict, with the JSON columns turned back into Python values."""
    out = dict(row)
    for field in JSON_FIELDS:
        if out.get(field) is not None:
            out[field] = json.loads(out[field])
    return out


class Store:
    def __init__(self, path=DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        # The web server may answer requests on different threads; that is safe here
        # because app/api/main.py lets only one request use the store at a time (its lock).
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row  # rows behave like dicts
        self.backup = migrations.migrate(self.conn, path)  # a copy, if an upgrade ran

    def _insert(self, sql, values):
        cursor = self.conn.execute(sql, values)
        self.conn.commit()
        return cursor.lastrowid

    # ---- runs and events ----

    def start_run(self, message, provider, model):
        return self._insert(
            "INSERT INTO runs (started_at, message, provider, model) VALUES (?, ?, ?, ?)",
            (now(), message, provider, model))

    def log(self, run_id, kind, data):
        """Add one event to a run's timeline, e.g. log(1, "tool_call", {...})."""
        return self._insert(
            "INSERT INTO events (run_id, at, kind, data) VALUES (?, ?, ?, ?)",
            (run_id, now(), kind, json.dumps(redact_data(data), ensure_ascii=False, default=str)))

    def events(self, run_id):
        rows = self.conn.execute("SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,))
        return [to_dict(row) for row in rows]

    def last_written_run(self):
        """The most recent run with written changes that undo can restore: Sheet rows,
        logbook entries and imported records, not new tabs or week tables (None if none)."""
        row = self.conn.execute(
            "SELECT MAX(run_id) FROM operations WHERE status IN (?, ?) "
            "AND kind IN ('sheet_row', 'logbook_entry', 'record')", UNDOABLE_STATUSES).fetchone()
        return row[0]

    def last_run_id(self):
        row = self.conn.execute("SELECT MAX(id) FROM runs").fetchone()
        return row[0]

    def waiting_runs(self):
        """Runs that still have proposed changes nobody approved or rejected, newest first."""
        rows = self.conn.execute(
            "SELECT DISTINCT run_id FROM operations WHERE status = ? ORDER BY run_id DESC",
            (PROPOSED,))
        return [row[0] for row in rows]

    def recent_runs(self, limit=20):
        """The newest runs first, each with how many of its changes are in each status,
        e.g. {"id": 5, "message": "sync", "statuses": {"written": 3, "rejected": 1}}."""
        runs = [dict(row) for row in self.conn.execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
        for run in runs:
            run["statuses"] = dict(self.conn.execute(
                "SELECT status, COUNT(*) FROM operations WHERE run_id = ? GROUP BY status",
                (run["id"],)).fetchall())
            run.update(self.run_outcome(run["id"]))
        return runs

    def run_outcome(self, run_id):
        """Whether a run ended in an error: {"failed": its plain reason or None,
        "saved": how many changes it saved for review}. A run fails when the agent
        stopped with an error (an "error" event with no "operation" in it)."""
        failed = None
        for (data,) in self.conn.execute(
                "SELECT data FROM events WHERE run_id = ? AND kind = 'error' ORDER BY id",
                (run_id,)):
            data = json.loads(data)
            if "operation" not in data:
                failed = data.get("message") or "the run stopped with an error"
        saved = self.conn.execute(
            "SELECT COUNT(*) FROM operations WHERE run_id = ?", (run_id,)).fetchone()[0]
        return {"failed": failed, "saved": saved}

    # ---- model calls ----

    LLM_CALL_FIELDS = ("run_id", "workspace", "at", "model", "kind", "step",
                       "tokens_in", "tokens_out", "ms", "outcome", "error")

    def add_llm_call(self, **call):
        """One model call for the call log (see app/llm/gateway.py)."""
        names = self.LLM_CALL_FIELDS
        if call.get("error"):
            call = {**call, "error": redact(call["error"])}  # never store a Sheet ID or path
        return self._insert(f"INSERT INTO llm_calls ({', '.join(names)}) VALUES "
                            f"({', '.join('?' * len(names))})", [call[n] for n in names])

    def llm_calls(self, run_id):
        rows = self.conn.execute("SELECT * FROM llm_calls WHERE run_id = ? ORDER BY id", (run_id,))
        return [dict(row) for row in rows]

    # ---- operations ----

    def add_operation(self, run_id, kind, target, proposal, issues):
        """Save a proposed change. Returns its id."""
        return self._insert(
            "INSERT INTO operations (run_id, kind, target, proposal, issues, status, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, kind, target, json.dumps(proposal, ensure_ascii=False),
             json.dumps(issues, ensure_ascii=False), PROPOSED, now(), now()))

    def operation(self, op_id):
        row = self.conn.execute("SELECT * FROM operations WHERE id = ?", (op_id,)).fetchone()
        return to_dict(row) if row else None

    def operations(self, run_id, status=None):
        sql, values = "SELECT * FROM operations WHERE run_id = ?", [run_id]
        if status:
            sql, values = sql + " AND status = ?", values + [status]
        return [to_dict(row) for row in self.conn.execute(sql + " ORDER BY id", values)]

    def update_proposal(self, op_id, proposal, issues):
        """Replace a still-proposed operation's content (used when refining a draft).
        The first proposal is kept in first_proposal, once: later changes never touch it."""
        self.conn.execute(
            "UPDATE operations SET first_proposal = COALESCE(first_proposal, proposal), "
            "proposal = ?, issues = ?, updated_at = ? WHERE id = ?",
            (json.dumps(proposal, ensure_ascii=False), json.dumps(issues, ensure_ascii=False),
             now(), op_id))
        self.conn.commit()

    def mark_interrupted(self):
        """At startup: every change still "approved" was being written when the app
        stopped. Mark each one interrupted, with a plain reason, so the user checks
        it. Only this database changes: no document is read or written, nothing is
        retried or undone. Returns the operation ids."""
        stuck = [row[0] for row in self.conn.execute(
            "SELECT id FROM operations WHERE status = ? ORDER BY id", (APPROVED,))]
        for op_id in stuck:
            run_id = self.operation(op_id)["run_id"]
            self.update_operation(op_id, INTERRUPTED, error=INTERRUPTED_REASON)
            self.log(run_id, "interrupted", {"operation": op_id, "reason": INTERRUPTED_REASON})
        return stuck

    def update_operation(self, op_id, status, **fields):
        """Change an operation's status, and optionally before / after / error."""
        sets, values = ["status = ?", "updated_at = ?"], [status, now()]
        for name in ("before", "after", "error"):
            if name in fields:
                value = fields[name]
                sets.append(f"{name} = ?")
                values.append(redact(value) if name == "error" else json.dumps(value, ensure_ascii=False))
        self.conn.execute(f"UPDATE operations SET {', '.join(sets)} WHERE id = ?", values + [op_id])
        self.conn.commit()
