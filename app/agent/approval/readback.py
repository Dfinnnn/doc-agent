"""After a write, the document is read back and compared with what was meant to be
written (P3). Only then is a change "written"; otherwise it is a "mismatch".

What was meant is built here from the proposal, the user's choice and the value
before, and execute() writes exactly these values, so the two never drift apart.

The comparison evens out only these, and nothing else (never case or wording):
- times:      "8:00", "08:00" and "08:00:00" are the same time;
- whitespace: spaces at the start and end of each line, blank lines, and "\\r\\n"
              versus "\\n" line endings;
- bullets:    the bullet sign in the logbook ("•", "*" or "-") and the spaces
              after it. Whether a line has a bullet still counts.
"""

import re

from app.agent.approval.operations import SHEET_FIELDS, SHEET_TEXT_FIELDS

TIME_FIELDS = ("clock_in", "clock_out", "break_time")
TIME = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")
BULLET = re.compile(r"^[•*\-]\s*")


def merge_text(old, new):
    """Append: keep the old text and add the new on a new line."""
    return f"{old}\n{new}" if old and new else (old or new)


def sheet_values(proposal, choice, before):
    """The values write_day is given: None means "keep what is there"."""
    values = {field: proposal.get(field) for field in SHEET_FIELDS}
    if choice == "append":
        for field in SHEET_TEXT_FIELDS:
            if values[field] is not None:
                values[field] = merge_text(before[field], values[field])
    return values


def logbook_activities(proposal, choice, before):
    """The task lines write_entry is given."""
    activities = list(proposal["activities"])
    if choice == "append":
        old = [line.lstrip("•").strip() for line in before["activities"].splitlines()]
        activities = [a for a in old if a] + activities
    return activities


def intended(op, choice, before, date_format):
    """What the document should hold after the write, in current_value()'s shape."""
    if op["kind"] == "sheet_row":
        values = sheet_values(op["proposal"], choice, before)
        return {f: before[f] if values[f] is None else values[f] for f in SHEET_FIELDS}
    from app.agent.approval.operations import day_of
    tasks = [t.strip().lstrip("*-•").strip() for t in logbook_activities(op["proposal"], choice, before)]
    bullets = op["proposal"].get("bullets", True)
    lines = [f"• {t}" if bullets else t for t in tasks if t]
    return {"date_text": f"{day_of(op):{date_format}}", "activities": "\n".join(lines)}


def same_time(value):
    """A time as (h, m, s) numbers, so "08:00" equals "08:00:00"; other text as it is."""
    match = TIME.fullmatch(str(value).strip())
    if not match:
        return str(value).strip()
    hours, minutes, seconds = match.groups()
    return (int(hours), int(minutes), int(seconds or 0))


def same_text(value):
    """Text with line endings, outer spaces per line and blank lines evened out."""
    lines = str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.strip() for line in lines if line.strip())


def same_activities(value):
    """Logbook activities: like same_text, and any bullet sign written as "• "."""
    return "\n".join(BULLET.sub("• ", line) for line in same_text(value).split("\n"))


def comparable(kind, field, value):
    if field in TIME_FIELDS:
        return same_time(value or "")
    if kind == "logbook_entry" and field == "activities":
        return same_activities(value)
    return same_text(value)


def differences(kind, meant, read_back):
    """Each field that reads back differently, e.g. "tasks reads back as 'X'"."""
    found = []
    for field, value in meant.items():
        now = (read_back or {}).get(field, "")
        if comparable(kind, field, value) != comparable(kind, field, now):
            found.append(f"{field} reads back as {now!r} (meant {value!r})")
    return found
