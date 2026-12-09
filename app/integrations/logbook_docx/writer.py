"""Writes the logbook: day entries, undo restores, reformatting and new week tables.

Every function here checks the week tables' shape before it changes anything, and
saves through files.save (temporary file, then one swap)."""

from copy import deepcopy

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from app.integrations.logbook_docx import files, settings, shape
from app.integrations.logbook_docx.layout import (
    BULLET, BULLET_INDENT, DATE_FORMAT, DAYS_PER_WEEK, EMPTY_LINES, FIRST_DAY_ROW, WEEK1_MONDAY,
    cell_text, find_week_tables, parse_day, week_header, week_of, weekend_rows,
)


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
        run.font.name = settings.FONT_NAME
        run.font.size = Pt(settings.FONT_SIZE)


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
    doc = files.open_logbook()
    shape.check_shape(doc)
    row = day_row(doc, day) or add_weekend_row(doc, day)
    date_cell, activities_cell = row.cells[0], row.cells[1]

    if (cell_text(date_cell) or cell_text(activities_cell)) and not overwrite:
        raise ValueError(f"{day:%d/%m/%Y} already has an entry; not overwriting it")

    # Drop any bullet the text already has ("*", "-", "•"), so it is never doubled
    tasks = [task.strip().lstrip("*-•").strip() for task in activities]
    set_cell_text(date_cell, [f"{day:{DATE_FORMAT}}"], align=settings.DATE_ALIGN)
    set_cell_text(activities_cell, [task for task in tasks if task], bullets=bullets,
                  align=WD_ALIGN_PARAGRAPH.LEFT)
    files.save(doc)  # safe save; fails if the file is open in Word


def restore_entry(day, date_text, activities_text):
    """Put back a day's cells exactly as read before (used by undo).

    activities_text is cell_text() output, e.g. "• task one\n• task two", or "".
    A weekend row that was empty before is removed again, since writing added it.
    """
    doc = files.open_logbook()
    shape.check_shape(doc)
    row = day_row(doc, day)
    if row is None:
        return  # nothing there: already as before
    if day.weekday() >= DAYS_PER_WEEK and not date_text and not activities_text:
        row._tr.getparent().remove(row._tr)
    else:
        lines = [line for line in activities_text.splitlines() if line.strip()]
        bullets = any(line.startswith(BULLET) for line in lines)  # plain wording stays plain
        tasks = [line.lstrip(BULLET).strip() for line in lines]
        set_cell_text(row.cells[0], [date_text] if date_text else [], align=settings.DATE_ALIGN)
        set_cell_text(row.cells[1], tasks, bullets=bullets, align=WD_ALIGN_PARAGRAPH.LEFT)
    files.save(doc)  # safe save; fails if the file is open in Word


def reformat_entries(replace_wording=None):
    """Apply the current font, size and alignment to every written entry, then save.

    replace_wording: {old text: new text} for plain rows such as "On leave".
    Only Date and Activities cells of day rows are touched; never the supervisor row.
    Returns how many entries were reformatted.
    """
    doc = files.open_logbook()
    shape.check_shape(doc)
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
            set_cell_text(row.cells[0], [date_text] if date_text else [], align=settings.DATE_ALIGN)
            set_cell_text(row.cells[1], tasks, bullets=bullets, align=WD_ALIGN_PARAGRAPH.LEFT)
            count += 1
    files.save(doc)  # safe save; fails if the file is open in Word
    return count


def clear_cell(cell, keep_lines=1):
    """Empty a cell but keep its look; keep at most keep_lines paragraphs."""
    for paragraph in cell.paragraphs[keep_lines:]:
        paragraph._p.getparent().remove(paragraph._p)
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run._r.getparent().remove(run._r)


def add_week_table(expected=None):
    """Add the next week's table after the last one, then save the file.

    Copies the last week table (and the page break before it) so the layout
    matches, writes a header from the computed dates and empties the day rows.
    The supervisor row is copied as it is and never filled in.
    expected: the week number the caller wants; if the next table would be a
    different week, nothing is changed and ValueError is raised.
    Returns the new week number.
    """
    doc = files.open_logbook()
    shape.check_shape(doc)  # the new table is a copy of the last one, so it must be intact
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

    files.save(doc)  # safe save; fails if the file is open in Word
    return week
