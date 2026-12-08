"""Reads the logbook's day rows and counts its week tables."""

from app.integrations.logbook_docx import files
from app.integrations.logbook_docx.layout import (
    FIRST_DAY_ROW, cell_text, find_week_tables, parse_day, week_dates, weekend_rows,
)


def read_logbook(doc=None):
    """Return one record (a dict) per day row. Mon-Fri dates are computed from the
    row position; weekend rows (extra rows) are dated by the date written in them."""
    doc = doc or files.open_logbook()
    records = []
    for week, table in enumerate(find_week_tables(doc), start=1):
        for offset, day in enumerate(week_dates(week)):
            row = table.rows[FIRST_DAY_ROW + offset]
            records.append({
                "week": week,
                "date": day,
                "date_text": cell_text(row.cells[0]),
                "activities": cell_text(row.cells[1]),
            })
        for row in weekend_rows(table):
            date_text = cell_text(row.cells[0])
            day = parse_day(date_text)
            if day is None:
                continue  # an extra row without a readable date: the audit reports it
            records.append({"week": week, "date": day, "date_text": date_text,
                            "activities": cell_text(row.cells[1]), "weekend_row": True})
    return records


def week_count():
    """How many week tables the logbook has now."""
    return len(find_week_tables(files.open_logbook()))
