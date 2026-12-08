"""Checks that the week tables are in order and each has the rows a week needs."""

import re

from app.integrations.logbook_docx import files
from app.integrations.logbook_docx.layout import (
    DAY_HEADER, DAYS_PER_WEEK, FIRST_DAY_ROW, SUPERVISOR_LABEL, WEEK_LABEL, cell_text,
    find_week_tables, ordinal, parse_day, week_dates, week_of, weekend_rows,
)


def order_problems(doc=None):
    """Week tables that are not where they should be, as plain sentences.

    Writes find a week's table by its position (the 3rd table is Week 3), so a
    missing, extra or moved table sends every later write to the wrong week.
    The header's week number and any dates already written must match the
    position; the header is only checked here, never used to place an entry.
    """
    doc = doc or files.open_logbook()
    # Two tables joined in Word shift every later table, so name only that cause
    joined = joined_weeks(doc)
    if joined:
        return joined
    problems = []
    for position, table in enumerate(find_week_tables(doc), start=1):
        header = re.search(r"Week\s+(\d+)", table.cell(0, 0).text)
        if header and int(header.group(1)) != position:
            problems.append(f"the {ordinal(position)} week table's header says Week "
                            f"{header.group(1)} (it should be Week {position})")
            continue
        shape = shape_problems(table, position)
        if shape:
            problems += shape
            continue
        for offset, day in enumerate(week_dates(position)):
            written = parse_day(cell_text(table.rows[FIRST_DAY_ROW + offset].cells[0]))
            if written and written != day:
                if week_of(written) != position:
                    where = f"which belongs to Week {week_of(written)}"
                else:  # this week's date one row off: a row above it is missing or extra
                    where = f"in the {day:%A} row: a row was deleted or moved in Word"
                problems.append(f"the {ordinal(position)} week table holds "
                                f"{written:%d/%m/%Y}, {where}")
                break
    return problems


def shape_problems(table, position):
    """What is wrong with one week table's rows, as plain sentences ([] if fine).

    Writes reach a day by its row number (Monday is row 3 in Word), so a deleted
    or added row would send them to the wrong day, or into the supervisor's row.
    A table must have: the DATE row, five day rows, any weekend rows (each dated
    with a Saturday or Sunday of this week), and the supervisor's row last.
    """
    name = f"the {ordinal(position)} week table"
    rows = table.rows
    if len(rows) < FIRST_DAY_ROW + DAYS_PER_WEEK + 1:
        return [f"{name} has {len(rows)} rows, fewer than a week needs: a row was deleted in Word"]
    if not cell_text(rows[-1].cells[0]).startswith(SUPERVISOR_LABEL):
        return [f"{name}'s last row is not the '{SUPERVISOR_LABEL}' row: a row was "
                "deleted or moved in Word"]
    if not cell_text(rows[FIRST_DAY_ROW - 1].cells[0]).upper().startswith(DAY_HEADER):
        return [f"{name}'s row {FIRST_DAY_ROW} is not the '{DAY_HEADER}' row: a row was "
                "deleted or moved in Word"]
    if any(cell_text(row.cells[0]).startswith(SUPERVISOR_LABEL) for row in rows[FIRST_DAY_ROW:-1]):
        return [f"{name} has a '{SUPERVISOR_LABEL}' row above its last row: a row was "
                "copied or moved in Word"]
    for row in weekend_rows(table):
        day = parse_day(cell_text(row.cells[0]))
        if day is None or day.weekday() < DAYS_PER_WEEK or week_of(day) != position:
            return [f"{name} has an extra row that is not a dated Saturday or Sunday of "
                    f"Week {position}: a row was added in Word"]
    return []


def check_shape(doc):
    """Stop before anything is changed if a week table is out of order or its rows
    are not where they should be (see order_problems). Every function that saves
    the logbook calls this first, so the supervisor's row is never written."""
    problems = order_problems(doc)
    if problems:
        raise ValueError(f"Nothing was written: {problems[0]}. Fix it in Word; "
                         "'python -m app.preflight' lists every problem.")


def joined_weeks(doc):
    """Week tables that also hold another week's header row further down: Word
    joins two tables when nothing sits between them. Plain sentences, [] if none."""
    problems = []
    for position, table in enumerate(find_week_tables(doc), start=1):
        for row in table.rows[1:]:
            text = row.cells[0].text.strip()
            if text.startswith(WEEK_LABEL):
                week = re.search(r"Week\s+(\d+)", text)
                name = f"Week {week.group(1)}" if week else "another week"
                problems.append(f"the {ordinal(position)} week table also holds {name}: two "
                                f"tables are joined in Word. Click in the {name} header row "
                                "and use Table Layout > Split Table")
                break
    return problems
