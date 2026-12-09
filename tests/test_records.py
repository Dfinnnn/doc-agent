"""The record store (Part 22): versions are added, never changed; the record points at its current one."""

import sqlite3

import pytest

from app.store import records
from app.store.db import Store

DAY = "2026-12-01"


def fields(**changes):
    out = {"mode": "WFO", "clock_in": "09:00", "clock_out": "18:00", "break_time": "01:00",
           "tasks": [{"text": "Fixed the login page", "origin": "notes"}],
           "challenges": [], "learnings": [{"text": "How sessions expire", "origin": "suggested"}],
           "next_steps": []}
    out.update(changes)
    return out


@pytest.fixture
def conn(tmp_path):
    return Store(tmp_path / "agent.db").conn


def test_a_saved_version_becomes_the_current_record(conn):
    version_id = records.save_version(conn, DAY, fields(), "log_update", source_notes="fixed login")
    now = records.current(conn, DAY)
    assert now["id"] == version_id and now["day"] == DAY
    assert now["workspace"] == records.DEFAULT_WORKSPACE
    assert now["tasks"] == [{"text": "Fixed the login page", "project": "", "origin": "notes"}]
    assert now["learnings"] == [{"text": "How sessions expire", "origin": "suggested"}]
    assert now["source_notes"] == "fixed login" and now["previous_version"] is None


def test_a_second_save_adds_a_version_and_keeps_the_first(conn):
    first = records.save_version(conn, DAY, fields(), "log_update")
    second = records.save_version(conn, DAY, fields(mode="WFH"), "refine")
    assert records.current(conn, DAY)["mode"] == "WFH"
    assert records.current(conn, DAY)["previous_version"] == first
    assert [v["id"] for v in records.history(conn, DAY)] == [first, second]
    assert records.version(conn, first)["mode"] == "WFO"


def test_no_record_for_a_day_never_saved(conn):
    assert records.current(conn, DAY) is None and records.history(conn, DAY) == []


def test_versions_can_never_be_changed_or_removed(conn):
    version_id = records.save_version(conn, DAY, fields(), "log_update")
    with pytest.raises(sqlite3.IntegrityError, match="never changed"):
        conn.execute("UPDATE record_versions SET mode = 'WFH' WHERE id = ?", (version_id,))
    with pytest.raises(sqlite3.IntegrityError, match="never removed"):
        conn.execute("DELETE FROM record_versions WHERE id = ?", (version_id,))
    conn.rollback()
    assert records.current(conn, DAY)["mode"] == "WFO"


@pytest.mark.parametrize("day, changes, origin, reason", [
    ("01/12/2026", {}, "log_update", "isoformat"),
    (DAY, {"mode": "Holiday"}, "log_update", "not one of"),
    (DAY, {}, "made_up", "Unknown record origin"),
    (DAY, {"tasks": [{"text": "x", "origin": "model"}]}, "log_update", "unknown origin"),
    (DAY, {"challenges": [{"text": "  ", "origin": "notes"}]}, "log_update", "no text"),
])
def test_content_the_record_must_not_hold_is_refused(conn, day, changes, origin, reason):
    with pytest.raises(ValueError, match=reason):
        records.save_version(conn, day, fields(**changes), origin)
    assert conn.execute("SELECT COUNT(*) FROM record_versions").fetchone()[0] == 0


def test_mode_values_come_from_the_worksheet_profile(conn, monkeypatch):
    monkeypatch.setitem(records.config.WORKSHEET, "modes", ["Office"])
    records.save_version(conn, DAY, fields(mode="Office"), "import")
    with pytest.raises(ValueError, match="not one of"):
        records.save_version(conn, DAY, fields(mode="WFO"), "import")


def test_a_failed_save_leaves_no_half_record(conn):
    # the version insert fails after the record row was added: both must be gone
    conn.execute("CREATE TRIGGER fail_version BEFORE INSERT ON record_versions "
                 "BEGIN SELECT RAISE(ABORT, 'disk trouble'); END")
    with pytest.raises(sqlite3.IntegrityError, match="disk trouble"):
        records.save_version(conn, DAY, fields(), "log_update")
    assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
