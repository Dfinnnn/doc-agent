"""Part 16: one regression test per bug from the audit (plan-v2 §7, P1a-g and the
24-week limit). Each failed on the code before its fix."""

from datetime import date

import pytest

from app import config
from tests.test_checks import TODAY, make_logbook, sheet_day, whats


# ---- P1a: a leave wording change works without a restart ----

def test_p1a_new_leave_wording_is_used_at_once(monkeypatch):
    from app.validation.checks import check_consistency
    monkeypatch.setitem(config.LOGBOOK["wording"], "leave", "Away on leave")
    _, records = make_logbook(1)
    findings = check_consistency([sheet_day(date(2026, 8, 19), "Leave", "")], records, TODAY)
    assert "write 'Away on leave'" in findings[0]["fix"]


# ---- P1d: only "log" and "log <number>" show the activity log ----

class FakeStore:
    def last_run_id(self):
        return 7

    def events(self, run):
        return []

    def start_run(self, *args):
        raise RuntimeError("went to the agent")


class FakeSession:
    store = FakeStore()


@pytest.mark.parametrize("text,run", [("log", 7), ("  LOG  ", 7), ("log 3", 3), ("Log 12", 12)])
def test_p1d_log_command_shows_the_activity_log(text, run):
    from app.agent.loop import handle_message
    reply = handle_message(FakeSession(), text)
    assert reply["kind"] == "log" and reply["run_id"] == run


@pytest.mark.parametrize("text", ["log meeting notes", "log 12 tasks done", "log meeting",
                                  "log today", "logging 3"])
def test_p1d_other_messages_starting_with_log_go_to_the_agent(text):
    from app.agent.loop import handle_message
    with pytest.raises(RuntimeError, match="went to the agent"):
        handle_message(FakeSession(), text)


# ---- P1b: undo of a plain logbook entry puts it back without a bullet ----

def test_p1b_restoring_a_plain_entry_keeps_it_plain(monkeypatch):
    from app.integrations import logbook_docx as lb
    from app.integrations.logbook_docx import files
    from tests.test_week_tables import make_logbook
    day = date(2026, 8, 19)
    doc = make_logbook([(1, date(2026, 8, 17))])
    monkeypatch.setattr(files, "open_logbook", lambda: doc)
    monkeypatch.setattr(files, "save", lambda d: None)

    def entry():
        return next(r for r in lb.read_logbook(doc) if r["date"] == day)

    lb.write_entry(day, ["On leave"], bullets=False)
    before = entry()
    lb.write_entry(day, ["Fixed a bug"], overwrite=True)  # the change being undone
    lb.restore_entry(day, before["date_text"], before["activities"])
    assert entry()["activities"] == before["activities"] == "On leave"


def test_p1b_restoring_a_bulleted_entry_keeps_its_bullets(monkeypatch):
    from app.integrations import logbook_docx as lb
    from app.integrations.logbook_docx import files
    from tests.test_week_tables import make_logbook
    day = date(2026, 8, 19)
    doc = make_logbook([(1, date(2026, 8, 17))])
    monkeypatch.setattr(files, "open_logbook", lambda: doc)
    monkeypatch.setattr(files, "save", lambda d: None)
    lb.write_entry(day, ["Task one", "Task two"])
    before = next(r for r in lb.read_logbook(doc) if r["date"] == day)
    lb.write_entry(day, ["Other"], overwrite=True)
    lb.restore_entry(day, before["date_text"], before["activities"])
    assert next(r for r in lb.read_logbook(doc) if r["date"] == day)["activities"] == before["activities"]


# ---- P1c: undo of a Sheet row whose time cells were empty ----

def test_p1c_empty_time_cells_are_written_back_empty(monkeypatch):
    from app.integrations import sheets
    day = date(2026, 11, 10)
    sent = []

    class Call:
        def __init__(self, body=None):
            self.body = body

        def execute(self):
            sent.append(self.body)

    class Values:
        def batchUpdate(self, spreadsheetId, body):
            return Call(body)

    class Service:
        def spreadsheets(self):
            return self

        def values(self):
            return Values()

    monkeypatch.setattr(sheets, "list_tabs", lambda: [{"title": sheets.tab_name(2026, 11)}])
    monkeypatch.setattr(sheets, "read_range",
                        lambda tab, cells, render=None: [[sheets.to_serial(day), 0.3, 0.7, 0.04, "", "WFO", "x"]])
    monkeypatch.setattr(sheets, "get_service", lambda: Service())
    # the undo of a write onto an empty row: every old value is ""
    sheets.write_day(day, clock_in="", clock_out="", break_time="", mode="", tasks="",
                     challenges="", learnings="", next_steps="", overwrite=True)
    times = sent[0]["data"][0]["values"][0]
    assert times == ["", "", ""]


def test_p1c_record_round_trips_an_empty_time(tmp_path, monkeypatch):
    from app.agent.approval import undo
    from app.store import records
    from tests.test_record_undo import DAY, ISO, approve
    from app.store.db import Store
    import tests.test_record_undo as tru
    store = Store(tmp_path / "agent.db")
    row = dict(tru.EMPTY)
    from app.agent.approval import decision
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)

    def execute(op, choice):
        before = dict(row)
        row.update({k: v for k, v in op["proposal"].items() if k in tru.EMPTY})
        return before, dict(row)
    monkeypatch.setattr(decision, "execute", execute)
    monkeypatch.setattr(undo, "current_value", lambda op: dict(row))
    monkeypatch.setattr(undo.sheets, "write_day", lambda day, overwrite, **values: row.update(values))

    approve(store, "Fixed login")  # no times: clock_in stays empty
    run_id = store.start_run("t", "fake", "fake")
    from app.agent.approval.decision import decide
    second = store.add_operation(run_id, "sheet_row", DAY, {
        "date": DAY, "mode": "WFO", "tasks": "Fixed login", "clock_in": "08:30",
        "source": "x", "origin": "log_update", "overwrite": True}, [])
    decide(store, run_id, [second], {}, lambda kind, data: None)
    assert records.current(store.conn, ISO)["clock_in"] == "08:30"
    assert "undone" in undo.undo(store, second, lambda kind, data: None)
    assert row["clock_in"] == ""
    assert records.current(store.conn, ISO)["clock_in"] == ""


# ---- P1e: a run that ends in an error still shows its saved proposals ----

def test_p1e_failed_run_returns_its_saved_proposals(monkeypatch):
    import app.api.main as main
    from tests.asgi import request

    class Session:
        store = object()
        messages = []

        def recorder(self, run_id):
            return lambda kind, data: None

    monkeypatch.setattr(main, "get_session", Session)
    monkeypatch.setattr(main, "refuse_if_waiting", lambda session: None)
    monkeypatch.setattr(main, "handle_message", lambda session, text: {
        "run_id": 5, "kind": "error", "text": "The model took too long to answer."})
    monkeypatch.setattr(main, "proposals", lambda store, run_id: [{"id": 11, "run": run_id}])
    status, _, body = request(main.app, "POST", "/api/chat", json={"text": "log update"})
    assert status == 200
    import json
    reply = json.loads(body)
    assert reply["kind"] == "error"
    assert reply["proposals"] == [{"id": 11, "run": 5}]
