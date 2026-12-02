"""Talks to the University Logbook (.docx) through python-docx."""

import os
import re
import shutil
import sys
from copy import deepcopy
from datetime import date, datetime, timedelta

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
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
FONT_NAME = PROFILE["font_name"]
FONT_SIZE = PROFILE["font_size"]
DATE_FORMAT = PROFILE["date_format"]       # full year, since the internship runs into 2027
EMPTY_LINES = PROFILE["empty_lines"]       # empty lines in a new Activities cell, as in the template
BULLET = PROFILE["bullet"]
DATE_ALIGN = getattr(WD_ALIGN_PARAGRAPH, PROFILE["date_align"].upper())  # e.g. "center"
BULLET_INDENT = Pt(PROFILE["bullet_indent_pt"])  # wrapped lines line up with the text, not the bullet


def refresh_style():
    """Re-read the style settings after the profile changed (font, size, date alignment)."""
    global FONT_NAME, FONT_SIZE, DATE_ALIGN
    FONT_NAME = PROFILE["font_name"]
    FONT_SIZE = PROFILE["font_size"]
    DATE_ALIGN = getattr(WD_ALIGN_PARAGRAPH, PROFILE["date_align"].upper())


# Settings the user may change by chat (structure such as columns or tables may not).
# name -> (path in the profile, how to check and convert the value)
def _font_size(value):
    size = int(value)
    if not 8 <= size <= 20:
        raise ValueError("font size must be between 8 and 20")
    return size


def _align(value):
    value = str(value).lower()
    if value not in ("left", "center", "right"):
        raise ValueError("alignment must be left, center or right")
    return value


def _week(value):
    week = int(value)
    if not 0 <= week <= 24:
        raise ValueError("signed week must be between 0 and 24")
    return week


def _text(value):
    value = str(value).strip()
    if not value:
        raise ValueError("the value cannot be empty")
    return value


SETTINGS = {
    "font_name": (["font_name"], _text),
    "font_size": (["font_size"], _font_size),
    "date_align": (["date_align"], _align),
    "leave_wording": (["wording", "leave"], _text),
    "public_holiday_wording": (["wording", "public_holiday"], _text),
    "signed_up_to_week": (["signed_up_to_week"], _week),
}


def get_setting(name):
    value = PROFILE
    for key in SETTINGS[name][0]:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def set_setting(name, value):
    """Change one whitelisted setting in the profile, save the file, refresh the style."""
    path = SETTINGS[name][0]
    target = PROFILE
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    config.save_profile("logbook", PROFILE)
    refresh_style()


def signed_week(day):
    """True if this date is in a week the supervisor has already signed (on the PDF)."""
    return week_of(day) <= PROFILE.get("signed_up_to_week", 0)


def week_dates(week):
    """Return the 5 dates (Mon-Fri) of a week, e.g. week_dates(1) -> 17/08 to 21/08."""
    monday = WEEK1_MONDAY + timedelta(weeks=week - 1)
    return [monday + timedelta(days=i) for i in range(DAYS_PER_WEEK)]


def open_logbook():
    """Open the logbook file set in LOGBOOK_PATH."""
    return Document(config.LOGBOOK_PATH)


def check_writable():
    """Raise PermissionError if the logbook can't be saved or is open in Word.

    Word does not always lock the file, and saving it later overwrites what the
    app wrote, so Word's owner file ("~$...") counts as open too. Opens the file
    for writing and closes it at once; nothing in it changes.
    """
    if word_owner_files():
        raise PermissionError(13, "open in Word", str(config.LOGBOOK_PATH))
    with open(config.LOGBOOK_PATH, "r+b"):
        pass


def save(doc):
    """Save the logbook safely: write a temporary file next to it, then swap it in
    with one step (os.replace). The logbook is always either the old version or the
    new one, never half of each. If anything fails, the temporary file is removed,
    the logbook is unchanged, and the error is raised as usual."""
    path = config.LOGBOOK_PATH
    temp = path.with_name(f".{path.stem}.saving{path.suffix}")  # never "~$...": that is Word's
    try:
        doc.save(temp)
        os.replace(temp, path)  # fails if Word has the file open
    finally:
        if temp.exists():
            temp.unlink()


# Before the first logbook change of each approval or undo, a copy goes into this
# folder next to the logbook (outside the repo); only the newest copies are kept.
BACKUP_FOLDER = "doc-agent backups"
KEEP_BACKUPS = 30


def backup():
    """Copy the logbook into the backups folder, named "<logbook name> <date time>",
    and delete this logbook's older copies beyond KEEP_BACKUPS. Returns the copy's
    file name. Copies of another logbook (testing / real) are never deleted here."""
    path = config.LOGBOOK_PATH
    folder = path.parent / BACKUP_FOLDER
    folder.mkdir(exist_ok=True)
    copy = folder / f"{path.stem} {datetime.now():%Y-%m-%d %H%M%S %f}{path.suffix}"
    shutil.copy2(path, copy)
    mine = re.compile(rf"{re.escape(path.stem)} \d{{4}}-\d{{2}}-\d{{2}} \d{{6}} \d{{6}}"
                      rf"{re.escape(path.suffix)}")
    copies = sorted(p for p in folder.iterdir() if mine.fullmatch(p.name))  # oldest first
    for old in copies[:-KEEP_BACKUPS]:
        old.unlink()
    return copy.name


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


def read_logbook(doc=None):
    """Return one record (a dict) per day row. Mon-Fri dates are computed from the
    row position; weekend rows (extra rows) are dated by the date written in them."""
    doc = doc or open_logbook()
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


def set_cell_text(cell, lines, bullets=False, align=None):
    """Replace a cell's text, one paragraph per line, in the logbook font.

    Reuses the cell's existing (empty) paragraphs so the row keeps its height;
    adds more paragraphs only if there are more lines.
    With bullets=True, each line becomes a left-aligned "• " point.
    align sets every line's alignment, so all rows look the same whatever the
    template's empty rows had.
    """
    paragraphs = cell.paragraphs
    while len(paragraphs) < len(lines):
        paragraphs.append(cell.add_paragraph())
    for i, paragraph in enumerate(paragraphs):
        for run in paragraph.runs:
            run._r.getparent().remove(run._r)  # clear what was there
        if i >= len(lines):
            continue
        text = lines[i]
        if align is not None:
            paragraph.alignment = align
        if bullets:
            text = f"{BULLET} {text}"
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.left_indent = BULLET_INDENT
            paragraph.paragraph_format.first_line_indent = -BULLET_INDENT
        run = paragraph.add_run(text)
        run.font.name = FONT_NAME
        run.font.size = Pt(FONT_SIZE)


def week_table(doc, day):
    if day < WEEK1_MONDAY:
        raise ValueError(f"{day:%d/%m/%Y} is before Week 1")
    week = week_of(day)
    tables = find_week_tables(doc)
    if week > len(tables):
        raise ValueError(f"Week {week} table does not exist yet; add it first")
    return tables[week - 1]


def day_row(doc, day):
    """Find the table row for a date. Mon-Fri: computed from the date.
    Saturday/Sunday: the extra row with that date written in it, or None."""
    table = week_table(doc, day)
    if day.weekday() < DAYS_PER_WEEK:
        # Only the day rows can be reached, so the supervisor row is never touched
        return table.rows[FIRST_DAY_ROW + day.weekday()]
    for row in weekend_rows(table):
        if parse_day(cell_text(row.cells[0])) == day:
            return row
    return None


def add_weekend_row(doc, day):
    """Add an extra row for weekend work: a copy of Friday's row, emptied, placed
    after Friday (and after Saturday's row for a Sunday), before the supervisor row."""
    table = week_table(doc, day)
    friday = table.rows[FIRST_DAY_ROW + DAYS_PER_WEEK - 1]
    anchor = friday._tr
    for row in weekend_rows(table):
        if (parse_day(cell_text(row.cells[0])) or day) < day:
            anchor = row._tr  # keep Saturday before Sunday
    new_tr = deepcopy(friday._tr)
    anchor.addnext(new_tr)
    row = next(r for r in table.rows if r._tr is new_tr)
    clear_cell(row.cells[0])
    clear_cell(row.cells[1], keep_lines=EMPTY_LINES)
    return row


def write_entry(day, activities, overwrite=False, bullets=True):
    """Write one day's Date and Activities cells, then save the file.

    activities is a list of tasks; each becomes one bullet point
    (bullets=False for plain wording such as "On leave").
    Weekend work gets its own extra row in that week's table.
    Refuses if the row already has text, unless overwrite=True.
    """
    doc = open_logbook()
    check_shape(doc)
    row = day_row(doc, day) or add_weekend_row(doc, day)
    date_cell, activities_cell = row.cells[0], row.cells[1]

    if (cell_text(date_cell) or cell_text(activities_cell)) and not overwrite:
        raise ValueError(f"{day:%d/%m/%Y} already has an entry; not overwriting it")

    # Drop any bullet the text already has ("*", "-", "•"), so it is never doubled
    tasks = [task.strip().lstrip("*-•").strip() for task in activities]
    set_cell_text(date_cell, [f"{day:{DATE_FORMAT}}"], align=DATE_ALIGN)
    set_cell_text(activities_cell, [task for task in tasks if task], bullets=bullets,
                  align=WD_ALIGN_PARAGRAPH.LEFT)
    save(doc)  # safe save; fails if the file is open in Word


def restore_entry(day, date_text, activities_text):
    """Put back a day's cells exactly as read before (used by undo).

    activities_text is cell_text() output, e.g. "• task one\n• task two", or "".
    A weekend row that was empty before is removed again, since writing added it.
    """
    doc = open_logbook()
    check_shape(doc)
    row = day_row(doc, day)
    if row is None:
        return  # nothing there: already as before
    if day.weekday() >= DAYS_PER_WEEK and not date_text and not activities_text:
        row._tr.getparent().remove(row._tr)
    else:
        tasks = [line.lstrip(BULLET).strip() for line in activities_text.splitlines() if line.strip()]
        set_cell_text(row.cells[0], [date_text] if date_text else [], align=DATE_ALIGN)
        set_cell_text(row.cells[1], tasks, bullets=True, align=WD_ALIGN_PARAGRAPH.LEFT)
    save(doc)  # safe save; fails if the file is open in Word


def reformat_entries(replace_wording=None):
    """Apply the current font, size and alignment to every written entry, then save.

    replace_wording: {old text: new text} for plain rows such as "On leave".
    Only Date and Activities cells of day rows are touched; never the supervisor row.
    Returns how many entries were reformatted.
    """
    doc = open_logbook()
    check_shape(doc)
    count = 0
    for table in find_week_tables(doc):
        rows = table.rows[FIRST_DAY_ROW:FIRST_DAY_ROW + DAYS_PER_WEEK] + weekend_rows(table)
        for row in rows:
            date_text, activities = cell_text(row.cells[0]), cell_text(row.cells[1])
            if not (date_text or activities):
                continue
            lines = activities.splitlines()
            bullets = any(line.startswith(BULLET) for line in lines)
            tasks = [line.lstrip(BULLET).strip() for line in lines]
            if replace_wording and not bullets and activities in replace_wording:
                tasks = [replace_wording[activities]]
            set_cell_text(row.cells[0], [date_text] if date_text else [], align=DATE_ALIGN)
            set_cell_text(row.cells[1], tasks, bullets=bullets, align=WD_ALIGN_PARAGRAPH.LEFT)
            count += 1
    save(doc)  # safe save; fails if the file is open in Word
    return count


def week_header(week):
    """The header text, built from the computed dates, e.g. "WEEK: Week 5 (14/09 – 18/09)"."""
    days = week_dates(week)
    return f"{WEEK_LABEL} Week {week} ({days[0]:%d/%m} – {days[-1]:%d/%m})"


def clear_cell(cell, keep_lines=1):
    """Empty a cell but keep its look; keep at most keep_lines paragraphs."""
    for paragraph in cell.paragraphs[keep_lines:]:
        paragraph._p.getparent().remove(paragraph._p)
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run._r.getparent().remove(run._r)


def week_count():
    """How many week tables the logbook has now."""
    return len(find_week_tables(open_logbook()))


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def order_problems(doc=None):
    """Week tables that are not where they should be, as plain sentences.

    Writes find a week's table by its position (the 3rd table is Week 3), so a
    missing, extra or moved table sends every later write to the wrong week.
    The header's week number and any dates already written must match the
    position; the header is only checked here, never used to place an entry.
    """
    doc = doc or open_logbook()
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


def word_owner_files():
    """Word's hidden owner files next to the logbook ("~$..."): Word has it open."""
    name = config.LOGBOOK_PATH.name
    folder = config.LOGBOOK_PATH.parent
    return [p for p in (folder / f"~${name[2:]}", folder / f"~${name}") if p.exists()]


def add_week_table(expected=None):
    """Add the next week's table after the last one, then save the file.

    Copies the last week table (and the page break before it) so the layout
    matches, writes a header from the computed dates and empties the day rows.
    The supervisor row is copied as it is and never filled in.
    expected: the week number the caller wants; if the next table would be a
    different week, nothing is changed and ValueError is raised.
    Returns the new week number.
    """
    doc = open_logbook()
    check_shape(doc)  # the new table is a copy of the last one, so it must be intact
    tables = find_week_tables(doc)
    week = len(tables) + 1
    if expected is not None and week != expected:
        raise ValueError(f"the next table would be Week {week}, not Week {expected}; "
                         "nothing was added")
    last = tables[-1]._tbl

    # What sits between the last two week tables (empty line + page break)
    body = list(doc.element.body.iterchildren())
    before_last = tables[-2]._tbl if len(tables) > 1 else last
    separator = body[body.index(before_last) + 1 : body.index(last)]
    # With nothing between the tables Word joins them into one: keep an empty line
    if not any(element.tag == qn("w:p") for element in separator):
        separator = [OxmlElement("w:p")]

    # Insert: last table, copied separator, new table
    anchor = last
    for element in separator + [last]:
        copy = deepcopy(element)
        anchor.addnext(copy)
        anchor = copy
    new_table = find_week_tables(doc)[week - 1]

    # Header: keep the first run's look (bold), replace the text
    header = new_table.cell(0, 0).paragraphs[0]
    header.runs[0].text = week_header(week)
    for run in header.runs[1:]:
        run._r.getparent().remove(run._r)

    # Empty the day rows, and drop any weekend rows copied from the previous week
    for offset in range(DAYS_PER_WEEK):
        row = new_table.rows[FIRST_DAY_ROW + offset]
        clear_cell(row.cells[0])
        clear_cell(row.cells[1], keep_lines=EMPTY_LINES)
    for row in weekend_rows(new_table):
        row._tr.getparent().remove(row._tr)

    save(doc)  # safe save; fails if the file is open in Word
    return week


if __name__ == "__main__":
    # Read-only view of the weeks and entries:  python -m app.integrations.logbook_docx
    # There is no write command here on purpose: every write goes through the app,
    # with a preview, your approval, the history and undo.
    if len(sys.argv) > 1:
        sys.exit("Usage: python -m app.integrations.logbook_docx   (no arguments; it only reads)\n"
                 "Writing is done in the app, with a preview and your approval.")

    doc = open_logbook()
    for week, table in enumerate(find_week_tables(doc), start=1):
        days = week_dates(week)
        print(f"Week {week}: computed {days[0]:%d/%m} - {days[-1]:%d/%m}"
              f"   header says: {table.cell(0, 0).text.strip()!r}")

    records = read_logbook(doc)
    filled = [r for r in records if r["activities"]]
    print(f"\n{len(records)} day rows, {len(filled)} with activities")
    for r in filled:
        print(f"  {r['date']:%d/%m/%Y}  {r['activities'][:60]!r}")
