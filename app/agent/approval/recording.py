"""Saves the day's record after a Sheet row was written and read back (Part 22).
Only decision.py calls this, after the write was confirmed."""

from app.agent.approval.operations import SHEET_TEXT_FIELDS, day_of
from app.store import records

# Which command proposed a Sheet row; set by the tools in code, never by the model
SHEET_ROW_ORIGINS = ("log_update", "refine", "write_sheet_rows")


def items(text, origin):
    """One item per non-empty line of a Sheet cell."""
    return [{"text": line.strip(), "origin": origin} for line in str(text).splitlines() if line.strip()]


def save_from_write(conn, op, after):
    """Save a new record version built from the read-back row `after`.
    Returns the version id. Raises (ValueError, sqlite3.Error) if it cannot be saved."""
    proposal = op["proposal"]
    origin = proposal.get("origin")
    if origin not in SHEET_ROW_ORIGINS:
        raise ValueError(f"the change does not say which command made it ({origin!r})")
    day = day_of(op).isoformat()
    suggested = proposal.get("suggested", [])
    fields = {name: after.get(name, "") for name in records.TIME_FIELDS + ("mode",)}
    for name in SHEET_TEXT_FIELDS:
        fields[name] = items(after.get(name, ""), "suggested" if name in suggested else "notes")
    if origin == "log_update":
        notes = proposal.get("source", "")
    elif origin == "refine":  # a refine rewords; the notes behind the day stay the same
        previous = records.current(conn, day)
        notes = previous["source_notes"] if previous else ""
    else:
        notes = ""
    return records.save_version(conn, day, fields, origin, operation_id=op["id"],
                                source_notes=notes)
