"""The app's own record of each day (scope-v2 §3), kept in the history database.

A record is one day in one workspace. Its content lives in record_versions: every save
adds a version (history is never changed; the database refuses), and the record points
at its current one. Nothing here talks to the documents; callers decide when to save.
"""

import json
from datetime import date

from app import config
from app.store.db import now

DEFAULT_WORKSPACE = "default"  # one workspace for now (rule R20)

# How a version got here, and where each item in it came from
VERSION_ORIGINS = ("log_update", "refine", "write_sheet_rows", "import", "undo")
# Weakest first: a refine that cannot tell which line became which uses the weakest one
ITEM_ORIGINS = ("suggested", "imported", "notes")

TIME_FIELDS = ("clock_in", "clock_out", "break_time")
ITEM_FIELDS = ("challenges", "learnings", "next_steps")
LIST_FIELDS = ("tasks",) + ITEM_FIELDS


def _check(day, fields, origin):
    """Refuse content the record must never hold. Raises ValueError with a plain reason."""
    date.fromisoformat(day)  # raises ValueError for anything but YYYY-MM-DD
    if origin not in VERSION_ORIGINS:
        raise ValueError(f"Unknown record origin '{origin}'")
    mode = fields.get("mode", "")
    if mode and mode not in config.WORKSHEET["modes"]:
        raise ValueError(f"Mode '{mode}' is not one of {config.WORKSHEET['modes']}")
    for name in LIST_FIELDS:
        for item in fields.get(name, []):
            if not str(item.get("text", "")).strip():
                raise ValueError(f"An item in {name} has no text")
            if item.get("origin") not in ITEM_ORIGINS:
                raise ValueError(f"An item in {name} has unknown origin '{item.get('origin')}'")


def _record_id(conn, day, workspace):
    row = conn.execute("SELECT id FROM records WHERE workspace = ? AND day = ?",
                       (workspace, day)).fetchone()
    return row[0] if row else None


def save_version(conn, day, fields, origin, operation_id=None, source_notes="",
                 workspace=DEFAULT_WORKSPACE):
    """Save a new version of a day's record and make it the current one, in one step.
    fields: mode, clock_in, clock_out, break_time (text) and tasks, challenges, learnings,
    next_steps (lists of {"text", "origin"}; tasks also "project"). Returns the version id."""
    _check(day, fields, origin)
    tasks = [{"text": t["text"], "project": t.get("project", ""), "origin": t["origin"]}
             for t in fields.get("tasks", [])]
    lists = {name: json.dumps([{"text": i["text"], "origin": i["origin"]}
                               for i in fields.get(name, [])], ensure_ascii=False)
             for name in ITEM_FIELDS}
    with conn:  # all of it, or nothing
        record_id = _record_id(conn, day, workspace)
        if record_id is None:
            record_id = conn.execute(
                "INSERT INTO records (workspace, day, created_at) VALUES (?, ?, ?)",
                (workspace, day, now())).lastrowid
        previous = conn.execute("SELECT current_version FROM records WHERE id = ?",
                                (record_id,)).fetchone()[0]
        version_id = conn.execute(
            "INSERT INTO record_versions (record_id, workspace, operation_id, previous_version, "
            "origin, mode, clock_in, clock_out, break_time, tasks, challenges, learnings, "
            "next_steps, source_notes, saved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, workspace, operation_id, previous, origin, fields.get("mode", ""),
             *(fields.get(name, "") for name in TIME_FIELDS),
             json.dumps(tasks, ensure_ascii=False), lists["challenges"], lists["learnings"],
             lists["next_steps"], source_notes, now())).lastrowid
        conn.execute("UPDATE records SET current_version = ? WHERE id = ?", (version_id, record_id))
    return version_id


def saved_by(conn, operation_id):
    """The version an operation saved, or None."""
    row = conn.execute("SELECT * FROM record_versions WHERE operation_id = ? AND origin != 'undo'",
                       (operation_id,)).fetchone()
    return _version_dict(row) if row else None


def is_current(conn, version_id):
    row = conn.execute("SELECT 1 FROM records WHERE current_version = ?", (version_id,)).fetchone()
    return row is not None


def undo_version(conn, version_id, operation_id):
    """Put the record back to what it was before version_id, in one step. History only
    grows: if there was an earlier version, a copy of it is added with origin "undo";
    if there was none, the record points at nothing (no record for that day).
    Returns the new version id, or None. Raises ValueError if the record changed since."""
    undone = version(conn, version_id)
    if undone is None:
        raise ValueError(f"record version {version_id} does not exist")
    with conn:
        if not is_current(conn, version_id):
            raise ValueError("the day's record was changed after this, so it is not put back")
        earlier = version(conn, undone["previous_version"]) if undone["previous_version"] else None
        if earlier is None:
            conn.execute("UPDATE records SET current_version = NULL WHERE id = ?",
                         (undone["record_id"],))
            return None
        new_id = conn.execute(
            "INSERT INTO record_versions (record_id, workspace, operation_id, previous_version, "
            "origin, mode, clock_in, clock_out, break_time, tasks, challenges, learnings, "
            "next_steps, source_notes, saved_at) "
            "SELECT record_id, workspace, ?, ?, 'undo', mode, clock_in, clock_out, break_time, "
            "tasks, challenges, learnings, next_steps, source_notes, ? "
            "FROM record_versions WHERE id = ?",
            (operation_id, version_id, now(), earlier["id"])).lastrowid
        conn.execute("UPDATE records SET current_version = ? WHERE id = ?",
                     (new_id, undone["record_id"]))
    return new_id


def _version_dict(row):
    out = dict(row)
    for name in LIST_FIELDS:
        out[name] = json.loads(out[name])
    return out


def version(conn, version_id):
    row = conn.execute("SELECT * FROM record_versions WHERE id = ?", (version_id,)).fetchone()
    return _version_dict(row) if row else None


def current(conn, day, workspace=DEFAULT_WORKSPACE):
    """The day's record as it is now (its current version, plus "day"), or None."""
    row = conn.execute(
        "SELECT v.*, r.day FROM records r JOIN record_versions v ON v.id = r.current_version "
        "WHERE r.workspace = ? AND r.day = ?", (workspace, day)).fetchone()
    return _version_dict(row) if row else None


def history(conn, day, workspace=DEFAULT_WORKSPACE):
    """Every version ever saved for the day, oldest first."""
    rows = conn.execute(
        "SELECT v.* FROM records r JOIN record_versions v ON v.record_id = r.id "
        "WHERE r.workspace = ? AND r.day = ? ORDER BY v.id", (workspace, day))
    return [_version_dict(row) for row in rows]


def between(conn, first_day, last_day, workspace=DEFAULT_WORKSPACE):
    """The current record of every day from first_day to last_day (YYYY-MM-DD, both
    included), oldest first. Days with no current version are left out."""
    rows = conn.execute(
        "SELECT v.*, r.day FROM records r JOIN record_versions v ON v.id = r.current_version "
        "WHERE r.workspace = ? AND r.day BETWEEN ? AND ? ORDER BY r.day",
        (workspace, first_day, last_day))
    return [_version_dict(row) for row in rows]


def as_row(record):
    """A record in the shape of a work-log row (date, times, Mode, and each list as
    one line per item), so the read tools reply the same from either source."""
    row = {"date": date.fromisoformat(record["day"]), "mode": record.get("mode", "")}
    row.update({name: record.get(name, "") for name in TIME_FIELDS})
    row.update({name: "\n".join(i["text"] for i in record.get(name, [])) for name in LIST_FIELDS})
    return row
