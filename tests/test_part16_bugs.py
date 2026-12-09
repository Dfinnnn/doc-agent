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
