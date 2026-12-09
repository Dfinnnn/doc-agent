"""Saves the day's record after a Sheet row was written and read back (Part 22).
Only decision.py calls this, after the write was confirmed."""

from app.agent.approval.operations import SHEET_TEXT_FIELDS, day_of
from app.store import records

# Which command proposed a Sheet row; set by the tools in code, never by the model
SHEET_ROW_ORIGINS = ("log_update", "refine", "write_sheet_rows")


def lines(text):
    """The non-empty lines of a Sheet cell."""
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def items(text, written, new_origin, earlier):
    """One item per line of the cell as read back. A line the day's previous record
    already had keeps its origin; a line this change wrote gets new_origin; any other
    line was already in the Sheet without a record, so it is "imported".
    earlier: the field's items in the previous record version ([] if none)."""
    known = {i["text"]: i["origin"] for i in earlier}
    out = []
    for line in lines(text):
        if line in known:
            origin = known[line]
        elif line in written:
            origin = new_origin
        else:
            origin = "imported"
        out.append({"text": line, "origin": origin})
    return out


def refined_items(text, earlier):
    """A refine only rewords, so it never makes a line's origin stronger. An unchanged
    line keeps its origin; a reworded one takes the origin of the line at the same place
    if the line count is the same, else the weakest origin the field had before."""
    known = {i["text"]: i["origin"] for i in earlier}
    new = lines(text)
    if not earlier:  # nothing to go by: the text was in the Sheet, not in a record
        weakest = "imported"
    else:
        weakest = min((i["origin"] for i in earlier), key=records.ITEM_ORIGINS.index)
    out = []
    for place, line in enumerate(new):
        if line in known:
            origin = known[line]
        elif len(new) == len(earlier):
            origin = earlier[place]["origin"]
        else:
            origin = weakest
        out.append({"text": line, "origin": origin})
    return out


def save_import(conn, op):
    """Save an approved import: exactly the previewed values, every item "imported",
    origin "import", no source notes. Returns the version id. Raises ValueError if the
    day already has a record (it was saved after the preview) or the values are refused."""
    proposal = op["proposal"]
    day = proposal["day"]
    if records.current(conn, day):
        raise ValueError(f"{op['target']} already has a record, so it is not imported again")
    fields = {name: proposal.get(name, "") for name in records.TIME_FIELDS + ("mode",)}
    for name in SHEET_TEXT_FIELDS:
        fields[name] = [{"text": line, "origin": "imported"} for line in lines(proposal.get(name))]
    return records.save_version(conn, day, fields, "import", operation_id=op["id"], source_notes="")


def save_from_write(conn, op, after):
    """Save a new record version built from the read-back row `after`.
    Returns the version id. Raises (ValueError, sqlite3.Error) if it cannot be saved."""
    proposal = op["proposal"]
    origin = proposal.get("origin")
    if origin not in SHEET_ROW_ORIGINS:
        raise ValueError(f"the change does not say which command made it ({origin!r})")
    day = day_of(op).isoformat()
    suggested = proposal.get("suggested", [])
    previous = records.current(conn, day)
    fields = {name: after.get(name, "") for name in records.TIME_FIELDS + ("mode",)}
    for name in SHEET_TEXT_FIELDS:
        earlier = previous[name] if previous else []
        if origin == "refine" and name in proposal:
            fields[name] = refined_items(after.get(name, ""), earlier)
            continue
        written = set(lines(proposal.get(name)))  # a field not in the proposal was kept as is
        fields[name] = items(after.get(name, ""), written,
                             "suggested" if name in suggested else "notes", earlier)
    if origin == "log_update":
        notes = proposal.get("source", "")
    elif origin == "refine":  # a refine rewords; the notes behind the day stay the same
        notes = previous["source_notes"] if previous else ""
    else:
        notes = ""
    return records.save_version(conn, day, fields, origin, operation_id=op["id"],
                                source_notes=notes)
