"""Part 24: the report profile, and a period's records (only the period's, rule R16)."""

import copy
from datetime import date

import pytest

from app.reports import period, profile
from app.store import records
from app.store.db import Store


def fields(task):
    return {"mode": "WFO", "tasks": [{"text": task, "origin": "notes"}],
            "challenges": [], "learnings": [], "next_steps": []}


@pytest.fixture
def conn(tmp_path):
    return Store(tmp_path / "agent.db").conn


def test_the_profile_loads_and_kinds_use_their_sections():
    loaded = profile.load()
    assert [s["number"] for s in profile.sections_for(loaded, "weekly")] == [3, 4, 5]
    assert [s["number"] for s in profile.sections_for(loaded, "monthly")] == [3, 4, 5]
    assert [s["number"] for s in profile.sections_for(loaded, "final")] == [1, 2, 3, 4, 5, 6]


def test_a_bad_profile_is_refused():
    bad = copy.deepcopy(profile.load())
    bad["sections"][2]["fields"] = ["salary"]
    with pytest.raises(ValueError, match="fields"):
        profile.check(bad)
    bad = copy.deepcopy(profile.load())
    bad["kinds"]["weekly"] = [3, 9]
    with pytest.raises(ValueError, match="unknown sections"):
        profile.check(bad)


def test_week_dates_are_computed_from_week_1():
    assert period.week(1).start == date(2026, 8, 17) and period.week(1).end == date(2026, 8, 23)
    span = period.weeks(1, 16)
    assert span.start == date(2026, 8, 17) and span.end == date(2026, 12, 6)
    assert period.month(2026, 10).end == date(2026, 10, 31)
    with pytest.raises(ValueError):
        period.weeks(5, 2)


def test_only_the_periods_records_are_returned(conn):
    for day in ("2026-08-16", "2026-08-17", "2026-08-23", "2026-08-24"):
        records.save_version(conn, day, fields(f"Task on {day}"), "import")
    days = [r["day"] for r in period.period_records(conn, period.week(1))]
    assert days == ["2026-08-17", "2026-08-23"]
