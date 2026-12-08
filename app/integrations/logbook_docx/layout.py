"""The logbook template's fixed layout (from profiles/logbook.json) and the week and date maths."""

from datetime import date, datetime, timedelta

from docx.shared import Pt

from app import config

# Layout and style come from profiles/logbook.json
PROFILE = config.LOGBOOK
# Week 1's Monday. Every week's dates are computed from this,
# never read from the header text (headers can contain copy-paste mistakes).
WEEK1_MONDAY = date.fromisoformat(PROFILE["week1_monday"])
WEEK_LABEL = PROFILE["week_label"]         # the first cell of every week table starts with this
FIRST_DAY_ROW = PROFILE["first_day_row"]   # row 0 = "WEEK: ...", row 1 = "DATE / ACTIVITIES"
DAYS_PER_WEEK = PROFILE["days_per_week"]   # Monday to Friday
DAY_HEADER = PROFILE["day_header"]         # the first cell of row 1 ("DATE")
# The last row of every week table is the supervisor's verify/stamp/comment row:
# never written. It is found by these words, not only by its place (shape_problems).
SUPERVISOR_LABEL = PROFILE["supervisor_label"]
DATE_FORMAT = PROFILE["date_format"]       # full year, since the internship runs into 2027
EMPTY_LINES = PROFILE["empty_lines"]       # empty lines in a new Activities cell, as in the template
BULLET = PROFILE["bullet"]
BULLET_INDENT = Pt(PROFILE["bullet_indent_pt"])  # wrapped lines line up with the text, not the bullet


def week_dates(week):
    """Return the 5 dates (Mon-Fri) of a week, e.g. week_dates(1) -> 17/08 to 21/08."""
    monday = WEEK1_MONDAY + timedelta(weeks=week - 1)
    return [monday + timedelta(days=i) for i in range(DAYS_PER_WEEK)]


def find_week_tables(doc):
    """Return the week tables in document order: the 1st is Week 1, the 2nd Week 2..."""
    return [t for t in doc.tables if t.cell(0, 0).text.strip().startswith(WEEK_LABEL)]


def cell_text(cell):
    """A cell's text, one line per paragraph, without the empty lines."""
    lines = [p.text.strip() for p in cell.paragraphs]
    return "\n".join(line for line in lines if line)


def week_of(day):
    return (day - WEEK1_MONDAY).days // 7 + 1


def weekend_rows(table):
    """Extra rows for weekend work: after Friday, before the supervisor row (the last row)."""
    return table.rows[FIRST_DAY_ROW + DAYS_PER_WEEK:-1]


def parse_day(text):
    try:
        return datetime.strptime(text.strip(), DATE_FORMAT).date()
    except ValueError:
        return None


def week_header(week):
    """The header text, built from the computed dates, e.g. "WEEK: Week 5 (14/09 – 18/09)"."""
    days = week_dates(week)
    return f"{WEEK_LABEL} Week {week} ({days[0]:%d/%m} – {days[-1]:%d/%m})"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
