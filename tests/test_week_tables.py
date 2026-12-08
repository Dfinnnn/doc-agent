"""Week tables must sit in order before the logbook is written, and week tables are
only added when the expected week matches. Small documents are built in memory here;
no logbook file is opened or saved."""

from copy import deepcopy
from datetime import timedelta

import pytest
from docx import Document
from docx.oxml.ns import qn

from app import config
from app.agent.approval import decision
from app.agent.approval.decision import check_logbook_plan
from app.integrations import logbook_docx as lb
from app.integrations.logbook_docx import files


def make_logbook(weeks):
    """A document with one table per item: (header week number, first date written or None).
    Each table has the template's rows: WEEK header, DATE row, Monday-Friday, supervisor."""
    doc = Document()
    for header_week, first in weeks:
        table = doc.add_table(rows=lb.FIRST_DAY_ROW + lb.DAYS_PER_WEEK + 1, cols=2)
        table.cell(0, 0).text = lb.week_header(header_week)
        table.cell(lb.FIRST_DAY_ROW - 1, 0).text = lb.DAY_HEADER
        table.rows[-1].cells[0].text = f"{lb.SUPERVISOR_LABEL}:\n\nOfficial Stamps:\n\nComment:"
        if first:
            table.rows[lb.FIRST_DAY_ROW].cells[0].text = f"{first:%d/%m/%Y}"
    return doc


def delete_row(table, index):
    table.rows[index]._tr.getparent().remove(table.rows[index]._tr)


def add_extra_row(table, date_text):
    """An extra row before the supervisor's row, like a weekend row (copy of Friday's)."""
    new = deepcopy(table.rows[lb.FIRST_DAY_ROW]._tr)
    table.rows[-1]._tr.addprevious(new)
    row = table.rows[-2]
    row.cells[0].text = date_text
    return row


def test_tables_in_order_have_no_problems():
    doc = make_logbook([(w, lb.week_dates(w)[0]) for w in (1, 2, 3)] + [(4, None)])
    assert lb.order_problems(doc) == []


def test_a_missing_week_shifts_everything_after_it():
    # The real case: Week 3's table was gone, so the 3rd table holds Week 4
    doc = make_logbook([(1, None), (2, None), (4, lb.week_dates(4)[0])])
    assert lb.order_problems(doc) == [
        "the 3rd week table's header says Week 4 (it should be Week 3)"]


def test_dates_from_another_week_are_found_even_with_a_right_header():
    doc = make_logbook([(1, None), (2, lb.week_dates(1)[0])])
    assert lb.order_problems(doc) == [
        "the 2nd week table holds 17/08/2026, which belongs to Week 1"]


# ---- the plan check before writing (decide) ----

def op(op_id, kind, target, proposal=None):
    return {"id": op_id, "kind": kind, "target": target, "proposal": proposal or {}, "issues": []}


@pytest.fixture
def logbook_with(monkeypatch):
    def setup(weeks, problems=()):
        monkeypatch.setattr(decision.logbook_docx, "week_count", lambda: weeks)
        monkeypatch.setattr(decision.logbook_docx, "order_problems", lambda: list(problems))
    return setup


def test_entry_in_an_existing_week_is_fine(logbook_with):
    logbook_with(12)
    check_logbook_plan([op(1, "logbook_entry", "05/11/2026")])


def test_entry_needs_its_week_table(logbook_with):
    # 10/11 is Week 13; the logbook has 12 tables and no Week 13 table is ticked
    logbook_with(12)
    with pytest.raises(ValueError, match="#7 \\(10/11/2026\\) needs the Week 13 table"):
        check_logbook_plan([op(7, "logbook_entry", "10/11/2026")])


def test_week_tables_must_be_ticked_in_order(logbook_with):
    # Run 18: Week 12 unticked, Week 13 ticked, on a logbook with 11 tables
    logbook_with(11)
    with pytest.raises(ValueError, match="next one to add is Week 12"):
        check_logbook_plan([op(2, "week_table", "Week 13", {"week": 13})])


def test_week_table_then_entry_is_fine(logbook_with):
    logbook_with(12)
    check_logbook_plan([op(2, "week_table", "Week 13", {"week": 13}),
                        op(7, "logbook_entry", "10/11/2026")])


def test_out_of_order_tables_stop_everything(logbook_with):
    logbook_with(11, ["the 3rd week table's header says Week 4 (it should be Week 3)"])
    with pytest.raises(ValueError, match="out of order: the 3rd week table"):
        check_logbook_plan([op(1, "logbook_entry", "05/11/2026")])


def test_add_week_table_changes_nothing_when_the_week_is_not_the_next(monkeypatch):
    doc = make_logbook([(1, None), (2, None)])
    saved = []
    monkeypatch.setattr(files, "open_logbook", lambda: doc)
    monkeypatch.setattr(files, "save", lambda d: saved.append(d))
    with pytest.raises(ValueError, match="would be Week 3, not Week 4; nothing was added"):
        lb.add_week_table(expected=4)
    assert saved == [] and len(lb.find_week_tables(doc)) == 2


def test_joined_tables_are_named_as_the_cause():
    # The real case: Week 4's rows were inside the Week 3 table, so the app saw Week 5 as 4th
    doc = make_logbook([(1, None), (2, None), (3, None), (5, None)])
    joined = lb.find_week_tables(doc)[2]
    joined.add_row().cells[0].text = lb.week_header(4)
    assert lb.order_problems(doc) == [
        "the 3rd week table also holds Week 4: two tables are joined in Word. Click in "
        "the Week 4 header row and use Table Layout > Split Table"]


def test_a_new_week_table_gets_an_empty_line_before_it(monkeypatch):
    # make_logbook puts tables right after each other, with nothing between them
    doc = make_logbook([(1, None), (2, None)])
    monkeypatch.setattr(files, "open_logbook", lambda: doc)
    monkeypatch.setattr(files, "save", lambda d: None)
    assert lb.add_week_table(expected=3) == 3
    new = lb.find_week_tables(doc)[2]._tbl
    assert new.getprevious().tag == qn("w:p")
    assert lb.order_problems(doc) == []


def test_word_owner_file_counts_as_open(tmp_path, monkeypatch):
    logbook = tmp_path / "SD23029_Intern Work Log Book (Testing).docx"
    logbook.write_bytes(b"x")
    monkeypatch.setattr(config, "LOGBOOK_PATH", logbook)
    lb.check_writable()  # no owner file: fine
    (tmp_path / "~$23029_Intern Work Log Book (Testing).docx").write_bytes(b"")
    with pytest.raises(PermissionError):
        lb.check_writable()


# ---- the shape of each week table: the supervisor's row is found by its words ----

SATURDAY_WEEK_2 = lb.week_dates(2)[0] + timedelta(days=5)


def test_a_weekend_row_dated_in_its_week_is_fine():
    doc = make_logbook([(1, None), (2, None)])
    add_extra_row(lb.find_week_tables(doc)[1], f"{SATURDAY_WEEK_2:%d/%m/%Y}")
    assert lb.order_problems(doc) == []


def test_a_deleted_day_row_is_found():
    doc = make_logbook([(1, None), (2, None)])
    delete_row(lb.find_week_tables(doc)[1], lb.FIRST_DAY_ROW + 2)  # Wednesday
    assert lb.order_problems(doc) == [
        "the 2nd week table has 7 rows, fewer than a week needs: a row was deleted in Word"]


def test_a_deleted_day_row_is_found_even_with_a_weekend_row():
    # Monday deleted, Saturday's row added: still 8 rows, but Saturday now sits in
    # Friday's place, so a "Friday" write would land in Saturday's row
    doc = make_logbook([(1, None), (2, None)])
    table = lb.find_week_tables(doc)[1]
    add_extra_row(table, f"{SATURDAY_WEEK_2:%d/%m/%Y}")
    delete_row(table, lb.FIRST_DAY_ROW)
    assert lb.order_problems(doc) == [
        f"the 2nd week table holds {SATURDAY_WEEK_2:%d/%m/%Y}, in the Friday row: "
        "a row was deleted or moved in Word"]


def test_a_missing_supervisor_row_is_found():
    doc = make_logbook([(1, None)])
    table = lb.find_week_tables(doc)[0]
    add_extra_row(table, "")
    delete_row(table, len(table.rows) - 1)
    assert lb.order_problems(doc) == [
        f"the 1st week table's last row is not the '{lb.SUPERVISOR_LABEL}' row: "
        "a row was deleted or moved in Word"]


def test_a_supervisor_row_above_the_last_row_is_found():
    doc = make_logbook([(1, None)])
    table = lb.find_week_tables(doc)[0]
    table.rows[lb.FIRST_DAY_ROW + 4].cells[0].text = f"{lb.SUPERVISOR_LABEL}:"
    assert lb.order_problems(doc) == [
        f"the 1st week table has a '{lb.SUPERVISOR_LABEL}' row above its last row: "
        "a row was copied or moved in Word"]


def test_a_missing_date_row_is_found():
    doc = make_logbook([(1, None)])
    table = lb.find_week_tables(doc)[0]
    delete_row(table, lb.FIRST_DAY_ROW - 1)
    add_extra_row(table, "")  # back to 8 rows, so only the DATE check can see it
    assert lb.order_problems(doc)[0].startswith("the 1st week table's row 2 is not the 'DATE' row")


@pytest.mark.parametrize("date_text", ["", "not a date", "25/08/2026"])  # 25/08 is a Tuesday
def test_an_extra_row_that_is_not_a_weekend_of_its_week_is_found(date_text):
    doc = make_logbook([(1, None), (2, None)])
    add_extra_row(lb.find_week_tables(doc)[1], date_text)
    assert lb.order_problems(doc) == [
        "the 2nd week table has an extra row that is not a dated Saturday or Sunday "
        "of Week 2: a row was added in Word"]


def test_every_logbook_save_refuses_a_broken_table_and_saves_nothing(monkeypatch):
    """The Part 13 check: with a day row deleted, no write, undo, reformat or new
    week table runs, nothing is saved, and the supervisor's row is untouched."""
    doc = make_logbook([(1, None), (2, None)])
    table = lb.find_week_tables(doc)[0]
    delete_row(table, lb.FIRST_DAY_ROW + 1)  # Tuesday: Friday's place is now the supervisor's
    supervisor_before = lb.cell_text(table.rows[-1].cells[0])
    saved = []
    monkeypatch.setattr(files, "open_logbook", lambda: doc)
    monkeypatch.setattr(files, "save", lambda d: saved.append(d))
    friday_week_1 = lb.week_dates(1)[4]
    writes = [
        lambda: lb.write_entry(friday_week_1, ["task"], overwrite=True),
        lambda: lb.restore_entry(friday_week_1, "", ""),
        lambda: lb.reformat_entries(),
        lambda: lb.add_week_table(expected=3),
    ]
    for write in writes:
        with pytest.raises(ValueError, match="Nothing was written: the 1st week table"):
            write()
    assert saved == []
    assert lb.cell_text(table.rows[-1].cells[0]) == supervisor_before
