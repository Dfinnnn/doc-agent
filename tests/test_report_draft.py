"""Part 24 Done-when: a final-report draft for Weeks 1-16 cites dates for every point and
the citation check passes. Fake records and a fake model only; nothing real is called."""

import json
from datetime import date, timedelta

import pytest

from app.agent.approval.preview import describe
from app.llm.gateway import Gateway
from app.reports import period, profile
from app.reports.draft import draft_report
from app.store import records
from app.store.db import Store
from app.tools import proposals
from app.tools.report import report

PROFILE = profile.load()


class FakeModel:
    """Writes one point per record, citing its date, using the record's own words.
    Remembers every date it was sent."""

    def __init__(self, invent=False):
        self.seen, self.calls, self.invent = [], 0, invent

    def chat_json(self, system, user):
        self.calls += 1
        sent = json.loads(user)
        points = []
        for r in sent["records"]:
            self.seen.append(r["date"])
            for field, items in r.items():
                if field != "date":
                    extra = " with Globex" if self.invent else ""
                    points.append(f"{items[0]['text']}{extra} ({r['date']})")
                    break
        return {"points": points}, {"in": 10, "out": 5}


def fields(n):
    return {"mode": "WFO",
            "tasks": [{"text": f"Built report module part {n}", "project": "Acme", "origin": "notes"}],
            "challenges": [{"text": f"Slow query number {n}", "origin": "notes"}],
            "learnings": [{"text": f"Indexing lesson {n}",
                           "origin": "suggested" if n == 8 else "notes"}],
            "next_steps": [{"text": f"Profile step {n}", "origin": "notes"}]}


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "agent.db")
    monday = date(2026, 8, 17)
    for week in range(18):  # Weeks 1-18: two days a week; Weeks 17-18 are outside the report
        for offset in (0, 2):
            day = monday + timedelta(weeks=week, days=offset)
            records.save_version(store.conn, day.isoformat(), fields(week * 3 + offset), "import")
    records.save_version(store.conn, "2026-08-14", fields(99), "import")  # before Week 1
    return store


def all_points(draft):
    return [p for s in draft["sections"] for g in s["groups"] for p in g["points"]]


def test_a_final_report_for_weeks_1_to_16_cites_every_point_and_passes(store):
    model = FakeModel()
    run = store.start_run("final report", "test", "fake")
    gateway = Gateway(model, "fake", store=store, run_id=run)
    draft, issues = draft_report(store.conn, gateway, period.weeks(1, 16), PROFILE)

    points = all_points(draft)
    assert points and all(p["text"].endswith(")") and p["issues"] == [] for p in points)
    assert not [i for i in issues if i["severity"] == "block"]
    assert draft["days_used"] == 32
    # Only Weeks 1-16 were sent: nothing from August 14th or from Weeks 17-18
    assert "14/08" not in model.seen and "07/12" not in model.seen and "14/12" not in model.seen
    # Section 3 is one call per month (Aug-Dec = 5), then sections 4, 5 and 6 one each
    assert model.calls == 8
    steps = {c["step"] for c in store.llm_calls(run)}
    assert steps == {"draft_report"} and len(store.llm_calls(run)) == 8
    months = [g["heading"] for g in draft["sections"][2]["groups"]]
    assert months == ["August 2026", "September 2026", "October 2026", "November 2026",
                      "December 2026"]
    # Sections 1 and 2 are labelled blanks, never drafted; 6 keeps its personal blank
    first, second = draft["sections"][:2]
    assert first["groups"] == [] and first["blank"].startswith("[To fill in")
    assert second["groups"] == [] and "never drafted" in second["blank"]
    assert draft["sections"][5]["blank"]
    # The learning that was a suggestion is marked
    assert any(p["suggested"] for p in all_points(draft) if "Indexing lesson 8" in p["text"])


def test_an_invented_name_blocks_the_report(store):
    draft, issues = draft_report(store.conn, Gateway(FakeModel(invent=True), "fake"),
                                 period.week(2), PROFILE)
    assert issues[0]["severity"] == "block"
    assert all("Globex" in p["issues"][0]["text"] for p in all_points(draft))


def test_the_report_tool_proposes_a_report_and_the_preview_shows_it(store):
    run = store.start_run("weekly report", "test", "fake")
    proposals.set_context(store, run, Gateway(FakeModel(), "fake", store=store, run_id=run))
    try:
        result = report("weekly", week=3)
    finally:
        proposals.set_context(None, None)
    op = store.operation(result["operation"])
    assert op["kind"] == "report" and op["target"] == "Week 3" and op["issues"] == []
    assert [s["number"] for s in op["proposal"]["sections"]] == [3, 4, 5]
    text = describe(op)
    assert "3. Work done, month by month" in text and "(31/08)" in text


def test_a_report_with_no_records_is_blocked(tmp_path):
    store = Store(tmp_path / "agent.db")
    _, issues = draft_report(store.conn, Gateway(FakeModel(), "fake"), period.week(1), PROFILE)
    assert any("no records" in i["text"] and i["severity"] == "block" for i in issues)


# Leaving out points at approval (Part 24, 6b): points are only removed, then re-checked

from app.agent.approval.decision import decide  # noqa: E402
from app.store.db import REJECTED, WRITTEN  # noqa: E402
from app import config  # noqa: E402


@pytest.fixture
def logbook(tmp_path, monkeypatch):
    folder = tmp_path / "Automation Daily Log"
    folder.mkdir()
    monkeypatch.setattr(config, "LOGBOOK_PATH", folder / "Logbook (Testing).docx")
    return folder


def proposed(store, draft, issues):
    run = store.start_run("weekly report", "test", "fake")
    return run, store.add_operation(run, "report", draft["label"], draft, issues)


def bad_week_2(store):
    """Week 2's draft with one invented point added: it fails, so the report is blocked."""
    draft, _ = draft_report(store.conn, Gateway(FakeModel(), "fake"), period.week(2), PROFILE)
    draft["sections"][0]["groups"][0]["points"].append({"id": "s3g1p9", "text": "Met Globex (24/08)"})
    from app.reports import citations
    issues = citations.check_report(draft, period.week(2), period.period_records(
        store.conn, period.week(2)), PROFILE)
    assert issues[0]["severity"] == "block"
    return draft, issues


def test_leaving_out_the_failing_points_lets_the_report_save(store, logbook):
    draft, issues = bad_week_2(store)
    run, op_id = proposed(store, draft, issues)
    results = decide(store, run, [op_id], {}, lambda k, d: None, omit={op_id: ["s3g1p9"]})
    op = store.operation(op_id)
    assert op["status"] == WRITTEN and "written" in results[0]
    assert "s3g1p9" not in json.dumps(op["proposal"]) and op["issues"] == []
    assert "s3g1p9" in json.dumps(op["first_proposal"])  # the original is kept


def test_leaving_out_a_passing_point_still_saves_and_a_failing_one_still_blocks(store, logbook):
    draft, issues = bad_week_2(store)
    run, op_id = proposed(store, draft, issues)
    decide(store, run, [op_id], {}, lambda k, d: None, omit={op_id: ["s3g1p1"]})
    assert store.operation(op_id)["status"] == REJECTED  # Globex is still there
    draft, _ = draft_report(store.conn, Gateway(FakeModel(), "fake"), period.week(2), PROFILE)
    run, op_id = proposed(store, draft, [])
    decide(store, run, [op_id], {}, lambda k, d: None, omit={op_id: ["s3g1p1"]})
    op = store.operation(op_id)
    assert op["status"] == WRITTEN and "s3g1p1" not in json.dumps(op["proposal"])


def test_an_unknown_point_id_is_refused_and_nothing_is_written(store, logbook):
    draft, issues = bad_week_2(store)
    run, op_id = proposed(store, draft, issues)
    with pytest.raises(ValueError, match="not points of this report: s9g9p9"):
        decide(store, run, [op_id], {}, lambda k, d: None, omit={op_id: ["s9g9p9"]})
    assert store.operation(op_id)["status"] == "proposed"
    assert not (logbook / "doc-agent reports").exists()
