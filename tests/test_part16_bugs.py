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

    class Store:  # Part 17 adds the run's outcome to an error reply
        def run_outcome(self, run_id):
            return {"failed": "The model took too long to answer.", "saved": 1}

    class Session:
        store = Store()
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


# ---- P1f: a new month proposes its tab (once) instead of a misleading error ----

def test_p1f_new_month_proposes_one_tab_and_plain_warnings(monkeypatch):
    from app.tools import log_update
    from app.tools.common import BLOCK
    from tests.test_log_update import draft
    saved = []

    def fake_save(kind, target, proposal, issues):
        saved.append({"kind": kind, "target": target, "proposal": proposal, "issues": issues})
        return len(saved)

    def missing_tab(year, month):  # what Google does for a tab that is not there
        raise RuntimeError("HttpError 400: Unable to parse range")

    monkeypatch.setattr(log_update, "save_proposal", fake_save)
    monkeypatch.setattr("app.tools.proposals.save_proposal", fake_save)
    monkeypatch.setattr(log_update, "propose_week_tables", lambda week: [])
    monkeypatch.setattr(log_update, "check_draft_against_notes", lambda notes, d: [])
    monkeypatch.setattr(log_update, "date_in_notes", lambda day, notes, today: True)
    monkeypatch.setattr(log_update.logbook_docx, "read_logbook", lambda: [])
    monkeypatch.setattr(log_update.sheets, "read_month", missing_tab)
    monkeypatch.setattr(log_update.sheets, "list_tabs", lambda: [{"title": "November2026"}])
    monkeypatch.setattr(log_update, "context_llm", lambda: "gateway")
    monkeypatch.setattr(log_update, "draft_log_update", lambda n, today, llm: [
        draft("01/12/2026", tasks="Built X.", mode="WFO"),
        draft("02/12/2026", tasks="Built Y.", mode="WFO")])

    log_update.log_update("notes")
    tabs = [s for s in saved if s["kind"] == "month_tab"]
    assert len(tabs) == 1                                   # one tab for both rows
    assert tabs[0]["proposal"] == {"year": 2026, "month": 12}
    rows = [s for s in saved if s["kind"] == "sheet_row"]
    assert len(rows) == 2
    for row in rows:
        texts = " ".join(i["text"] for i in row["issues"])
        assert "xlsx" not in texts and "cannot be read" not in texts
        assert "December2026 does not exist yet; it is proposed too" in texts
        assert not any(i["severity"] == BLOCK for i in row["issues"])


# ---- P1g: an empty model reply is a plain, logged error ----

@pytest.mark.parametrize("content", [None, "", "   "])
def test_p1g_empty_model_reply_is_a_plain_logged_error(tmp_path, content):
    from types import SimpleNamespace
    from app.errors import explain
    from app.llm.gateway import Gateway
    from app.llm.openai_compat import OpenAICompatLLM
    from app.store.db import Store

    adapter = OpenAICompatLLM("fake-model", "test-key", "http://127.0.0.1:9/v1")
    response = SimpleNamespace(usage=None, choices=[
        SimpleNamespace(message=SimpleNamespace(content=content))])
    adapter.client = SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=lambda **kwargs: response)))
    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("test", "fake", "fake-model")
    gateway = Gateway(adapter, "fake-model", store, run_id)

    with pytest.raises(ValueError) as caught:
        gateway.chat_json("system", "user", step="draft_report")
    message = explain(caught.value)
    assert message == "The model sent an empty answer. Try again."
    call = store.llm_calls(run_id)[0]
    assert call["outcome"] == "error" and call["error"] == message


# ---- P2: no week past the profile's last week can be proposed ----

class OpStore:
    """Just enough of the store for save_proposal: keeps each operation's issues."""
    def __init__(self):
        self.ops = []

    def add_operation(self, run_id, kind, target, proposal, issues):
        self.ops.append({"id": len(self.ops) + 1, "kind": kind, "target": target,
                         "proposal": proposal, "issues": issues})
        return len(self.ops)

    def operations(self, run_id, status=None):
        return self.ops


@pytest.fixture
def proposing(monkeypatch):
    from app.tools import proposals
    store = OpStore()
    monkeypatch.setattr(proposals, "CONTEXT", {"store": store, "run_id": 1, "llm": None})
    monkeypatch.setattr(proposals, "logbook_order_problems", lambda: [])

    def blocked(op_id):
        return [i["text"] for i in store.ops[op_id - 1]["issues"] if i["severity"] == "block"]
    return proposals, blocked


def test_p2_last_week_comes_from_the_profile():
    assert config.LOGBOOK["last_week"] == 24


@pytest.mark.parametrize("day,week,allowed", [
    ("25/01/2027", 24, True),    # Monday of Week 24
    ("31/01/2027", 24, True),    # its Sunday (weekend work row)
    ("01/02/2027", 25, False),   # Monday of Week 25
])
def test_p2_logbook_entry_boundary(proposing, day, week, allowed):
    proposals, blocked = proposing
    from app.integrations import logbook_docx
    from app.tools.common import parse_date
    assert logbook_docx.week_of(parse_date(day)) == week  # counted from Week 1 (17/08)
    op = proposals.save_proposal("logbook_entry", day, {"date": day, "activities": ["x"]}, [])
    assert (blocked(op) == []) is allowed


@pytest.mark.parametrize("week,allowed", [(24, True), (25, False)])
def test_p2_week_table_boundary(proposing, week, allowed):
    proposals, blocked = proposing
    op = proposals.save_proposal("week_table", f"Week {week}", {"week": week, "header": "h"}, [])
    assert (blocked(op) == []) is allowed


def test_p2_week_table_tool_blocks_past_the_last_week(proposing, monkeypatch):
    proposals, blocked = proposing
    from app.tools import write_tools
    monkeypatch.setattr(write_tools.logbook_docx, "open_logbook", lambda: None)
    monkeypatch.setattr(write_tools.logbook_docx, "find_week_tables", lambda doc: [None] * 23)
    result = write_tools.add_week_table(25)
    ops = [w["operation"] for w in result["weeks"]]
    assert [blocked(op) == [] for op in ops] == [True, False]  # Week 24 ok, Week 25 blocked


def test_p2_sync_respects_the_last_week(proposing, monkeypatch):
    proposals, blocked = proposing
    from datetime import date as d
    from app.tools import sync
    monkeypatch.setattr(sync, "propose_week_tables", lambda week: [])
    monkeypatch.setattr(sync, "context_llm", lambda: "gateway")
    monkeypatch.setattr(sync.logbook_docx, "read_logbook", lambda *a: [])
    class Later(d):  # sync stops at today; let "today" be after both days
        @classmethod
        def today(cls):
            return d(2027, 2, 5)
    monkeypatch.setattr(sync, "date", Later)
    days = [d(2027, 1, 29), d(2027, 2, 1)]  # Friday of Week 24, Monday of Week 25
    monkeypatch.setattr(sync.sheets, "read_month", lambda y, m: [
        {"date": day, "mode": "WFO", "tasks": "Built X."} for day in days if day.month == m])
    monkeypatch.setattr(sync, "draft_sync", lambda items, llm: {
        i["date"]: ["Built X."] for i in items})
    monkeypatch.setattr(sync, "check_draft_against_notes", lambda notes, draft: [])
    sync.sync("29/01/2027", "01/02/2027")
    by_target = {op["target"]: blocked(op["id"]) for op in proposals.CONTEXT["store"].ops}
    assert by_target["29/01/2027"] == []
    assert by_target["01/02/2027"] != []
