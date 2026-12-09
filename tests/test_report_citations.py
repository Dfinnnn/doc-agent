"""Part 24: the citation check is code. Every point cites dates inside the period that
have records, and uses only names and numbers from those records."""

import pytest

from app.reports import citations, period, profile

PROFILE = profile.load()
SECTION_3 = next(s for s in PROFILE["sections"] if s["number"] == 3)
SECTION_4 = next(s for s in PROFILE["sections"] if s["number"] == 4)
WEEK_8 = period.week(8)  # 05/10/2026 to 11/10/2026


def record(day, task, project="", learning=None, learning_origin="notes"):
    return {"day": day, "mode": "WFO",
            "tasks": [{"text": task, "project": project, "origin": "notes"}],
            "challenges": [], "next_steps": [],
            "learnings": [{"text": learning, "origin": learning_origin}] if learning else []}


BY_DAY = {r["day"]: r for r in [
    record("2026-10-05", "Built the invoice export for 3 clients", "Acme"),
    record("2026-10-07", "Fixed the login timeout", learning="How tokens expire",
           learning_origin="suggested"),
]}


def check(text, section=SECTION_3):
    return citations.check_point(text, section, WEEK_8, BY_DAY, PROFILE)


def blocks(issues):
    return [i["text"] for i in issues if i["severity"] == "block"]


def test_a_point_backed_by_its_records_passes():
    issues, suggested = check("Built the invoice export for 3 clients on Acme (05/10).")
    assert issues == [] and suggested is False


def test_a_point_with_no_citation_is_blocked():
    assert "no citation" in blocks(check("Built the invoice export.")[0])[0]


@pytest.mark.parametrize("text, why", [
    ("Fixed the login timeout (06/10)", "has no record"),
    ("Fixed the login timeout (07/09)", "outside Week 8"),
    ("Fixed the login timeout (31/02)", "not a date"),
])
def test_bad_cited_dates_are_blocked(text, why):
    assert why in blocks(check(text)[0])[0]


def test_a_date_outside_the_period_is_blocked_even_if_a_record_exists():
    by_day = {**BY_DAY, "2026-09-07": record("2026-09-07", "Fixed the login timeout")}
    issues, _ = citations.check_point("Fixed the login timeout (07/09)", SECTION_3, WEEK_8,
                                      by_day, PROFILE)
    assert "outside Week 8" in blocks(issues)[0]


def test_names_and_numbers_must_be_in_the_cited_records():
    issues, _ = check("Built the invoice export for 5 clients at Globex (05/10)")
    assert blocks(issues) == ["not in the cited records: 5, Globex"]
    # In a record, but not in the one cited
    assert blocks(check("Built the invoice export for Acme (07/10)")[0]) == [
        "not in the cited records: Acme"]


def test_a_point_from_an_approved_suggestion_is_marked():
    issues, suggested = check("Learned how tokens expire (07/10)", SECTION_4)
    assert issues == [] and suggested is True


def test_the_report_gets_one_block_issue_when_any_point_fails():
    draft = {"sections": [{"number": 3, "groups": [{"heading": None, "points": [
        {"text": "Fixed the login timeout (07/10)"},
        {"text": "Met the CEO (07/10)"}]}]}]}
    issues = citations.check_report(draft, WEEK_8, list(BY_DAY.values()), PROFILE)
    assert issues[0]["severity"] == "block" and "1 point(s)" in issues[0]["text"]
    first, second = draft["sections"][0]["groups"][0]["points"]
    assert first["issues"] == [] and blocks(second["issues"]) == ["not in the cited records: CEO"]
