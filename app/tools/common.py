"""Shared helpers for the tools: dates and ranges, short records, and the issue format."""

from datetime import datetime

from app.constants import DATE_FORMAT, SHEET_TEXT_FIELDS  # also imported from here by the tools


MAX_DAYS = 62  # longest range one read may cover, to keep replies small


def parse_date(text):
    return datetime.strptime(text, DATE_FORMAT).date()


def parse_range(date_from, date_to=None):
    start = parse_date(date_from)
    end = parse_date(date_to) if date_to else start
    if end < start:
        raise ValueError("date_to is before date_from")
    if (end - start).days >= MAX_DAYS:
        raise ValueError(f"Range is longer than {MAX_DAYS} days; ask for a shorter range")
    return start, end


def months_between(start, end):
    """(year, month) for every month the range touches."""
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)


def compact(record):
    """Drop empty fields and format the date, so replies stay short."""
    out = {"date": f"{record['date']:{DATE_FORMAT}}"}
    out.update({k: v for k, v in record.items() if k != "date" and v not in ("", None)})
    return out


NOT_WRITTEN = "not written: shown to the user for approval"




# Issue severities: "block" cannot be approved; "conflict" needs overwrite/append/skip;
# "warn" is shown but can be approved.
BLOCK, CONFLICT, WARN = "block", "conflict", "warn"


def issue(text, severity):
    return {"text": text, "severity": severity}


def is_time(text):
    try:
        datetime.strptime(text, "%H:%M")
        return True
    except (TypeError, ValueError):
        return False
