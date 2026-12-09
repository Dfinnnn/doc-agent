"""What a proposed change is: its kinds and write order, its fields, its date, and what
its target holds in the document now."""

from datetime import datetime

from app.agent.snapshot import Snapshot
from app.store.db import PROPOSED


DATE_FORMAT = "%d/%m/%Y"


# Structure first, so entries find their tab / week table when they are written
# Settings first (so entries in the same approval use them), then structure, then entries
ORDER = {"setting": -1, "month_tab": 0, "week_table": 1, "sheet_row": 2, "logbook_entry": 3,
         "record": 4, "report": 5}  # a record touches no document; a report is a new file


SHEET_FIELDS = ["clock_in", "clock_out", "break_time", "mode",
                "tasks", "challenges", "learnings", "next_steps"]


SHEET_TEXT_FIELDS = ["tasks", "challenges", "learnings", "next_steps"]


def day_of(op):
    return datetime.strptime(op["target"], DATE_FORMAT).date()


def current_value(op, snapshot=None):
    """What is in the document now for this operation (None for new structure).
    snapshot: the documents read once for a whole preview; without one, the
    document is read fresh (before and after a write, and for undo)."""
    snapshot = snapshot or Snapshot()
    if op["kind"] == "sheet_row":
        day = day_of(op)
        records = {r["date"]: r for r in snapshot.sheet_month(day.year, day.month)}
        record = records.get(day, {})
        return {field: record.get(field, "") for field in SHEET_FIELDS}
    if op["kind"] == "logbook_entry":
        day = day_of(op)
        record = next((r for r in snapshot.logbook() if r["date"] == day), {})
        return {"date_text": record.get("date_text", ""), "activities": record.get("activities", "")}
    return None


def pending_ops(store, run_id):
    """This run's proposed operations, in the order they would be written."""
    return sorted(store.operations(run_id, PROPOSED), key=lambda o: (ORDER[o["kind"]], o["id"]))
