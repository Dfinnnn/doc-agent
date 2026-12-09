"""A preview reads each document once, however many changes it shows (finding A2).
Writes still read fresh, before and after. The logbook is a small .docx made in
pytest's temporary folder; the Sheet is faked, so nothing reaches Google."""

from datetime import date, timedelta

import pytest
from docx import Document

from app import config
from app.agent.approval import terminal, writing
from app.api import main
from app.integrations import logbook_docx as lb
from app.integrations.logbook_docx import files
from app.store.db import PROPOSED


class FakeStore:
    """Holds one run's proposed operations, like the history database."""

    def __init__(self, ops):
        self.ops = ops

    def operations(self, run_id, status=None):
        return [op for op in self.ops if status in (None, PROPOSED)]

    def update_operation(self, op_id, status, **fields):
        pass  # answering "n" rejects every change; nothing to keep here


def entry(op_id, day):
    return {"id": op_id, "kind": "logbook_entry", "target": f"{day:%d/%m/%Y}", "issues": [],
            "proposal": {"activities": [f"task {op_id}"], "bullets": True}}


def sheet_row(op_id, day):
    return {"id": op_id, "kind": "sheet_row", "target": f"{day:%d/%m/%Y}", "issues": [],
            "proposal": {"tasks": f"task {op_id}"}}


@pytest.fixture
def logbook_opens(tmp_path, monkeypatch):
    """A 12-week logbook file (60 day rows; Monday of Week 1 already filled in).
    Returns a list that gets one item each time the .docx is opened."""
    doc = Document()
    for week in range(1, 13):
        table = doc.add_table(rows=lb.FIRST_DAY_ROW + lb.DAYS_PER_WEEK + 1, cols=2)
        table.cell(0, 0).text = lb.week_header(week)
        table.cell(lb.FIRST_DAY_ROW - 1, 0).text = lb.DAY_HEADER
        table.rows[-1].cells[0].text = f"{lb.SUPERVISOR_LABEL}:\n\nOfficial Stamps:\n\nComment:"
    first = doc.tables[0].rows[lb.FIRST_DAY_ROW].cells
    first[0].text, first[1].text = "17/08/2026", "• old task"
    path = tmp_path / "logbook (Testing).docx"
    doc.save(path)
    monkeypatch.setattr(config, "LOGBOOK_PATH", path)

    opens = []
    real_document = files.Document

    def counted(*args, **kwargs):
        opens.append(args)
        return real_document(*args, **kwargs)
    monkeypatch.setattr(files, "Document", counted)
    return opens


@pytest.fixture
def sheet_reads(monkeypatch):
    """A fake Sheet: every day of a month has an empty row, except 01/10/2026, whose
    tasks say "old tasks". Returns a list of the (year, month) tabs read, one per read."""
    reads = []

    def read_month(year, month):
        reads.append((year, month))
        day, rows = date(year, month, 1), []
        while day.month == month:
            rows.append({"date": day, "tasks": "old tasks" if day == date(2026, 10, 1) else ""})
            day += timedelta(days=1)
        return rows
    monkeypatch.setattr(writing.sheets, "read_month", read_month)
    return reads


def test_a_60_entry_preview_opens_the_logbook_once(logbook_opens):
    days = [day for week in range(1, 13) for day in lb.week_dates(week)]
    store = FakeStore([entry(i, day) for i, day in enumerate(days, start=1)])
    cards = main.proposals(store, run_id=1)
    assert len(cards) == 60
    assert len(logbook_opens) == 1
    assert cards[0]["fields"][0]["old"] == "• old task"  # the old value is still right
    assert cards[1]["fields"][0] == {"name": "activities", "old": "", "new": "• task 2"}


def test_a_60_row_preview_reads_each_sheet_month_once(sheet_reads):
    days = [date(2026, 10, 1) + timedelta(days=n) for n in range(60)]  # October and November
    store = FakeStore([sheet_row(i, day) for i, day in enumerate(days, start=1)])
    cards = main.proposals(store, run_id=1)
    assert len(cards) == 60
    assert sheet_reads == [(2026, 10), (2026, 11)]
    assert cards[0]["fields"] == [{"name": "tasks", "old": "old tasks", "new": "task 1",
                                   "suggested": False}]


def test_the_terminal_preview_reads_the_logbook_once(logbook_opens, capsys):
    store = FakeStore([entry(i, day) for i, day in enumerate(lb.week_dates(2), start=1)])
    terminal.review(store, 1, lambda kind, data: None, None, input_fn=lambda question: "n")
    assert len(logbook_opens) == 1
    assert "#5  logbook_entry  28/08/2026" in capsys.readouterr().out


def test_a_read_that_fails_is_tried_once_per_preview(monkeypatch):
    reads = []

    def no_tab(year, month):
        reads.append((year, month))
        raise ValueError("There is no November2026 tab")
    monkeypatch.setattr(writing.sheets, "read_month", no_tab)
    days = [date(2026, 11, 1) + timedelta(days=n) for n in range(30)]
    cards = main.proposals(FakeStore([sheet_row(i, d) for i, d in enumerate(days, 1)]), 1)
    assert reads == [(2026, 11)]
    assert all(card["note"].startswith("cannot read the current row") for card in cards)


def test_a_write_reads_the_sheet_fresh_before_and_after(sheet_reads, monkeypatch):
    monkeypatch.setattr(writing.sheets, "write_day", lambda day, **values: None)
    writing.execute(sheet_row(1, date(2026, 10, 2)), "write")
    assert sheet_reads == [(2026, 10), (2026, 10)]  # before, then the read-back after
