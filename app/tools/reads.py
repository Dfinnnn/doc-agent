"""The read tools: the work log, the logbook, a text search and the audit. They change nothing."""

from datetime import date

from app.errors import explain
from app.integrations import logbook_docx, sheets
from app.tools.common import compact, months_between, parse_range
from app.validation import audit as audit_module
from app.validation.checks import FIRST_DAY


def read_sheet(date_from, date_to=None):
    start, end = parse_range(date_from, date_to)
    days, problems = [], []
    for year, month in months_between(start, end):
        try:
            records = sheets.read_month(year, month)
        except Exception as error:  # missing tab, broken headers...
            problems.append(f"{sheets.tab_name(year, month)}: {explain(error)}")
            continue
        days += [compact(r) for r in records if start <= r["date"] <= end]
    return {"days": days, "problems": problems}


def read_logbook(date_from, date_to=None):
    start, end = parse_range(date_from, date_to)
    records = [r for r in logbook_docx.read_logbook() if start <= r["date"] <= end]
    weeks = len(logbook_docx.find_week_tables(logbook_docx.open_logbook()))
    return {
        "days": [compact({"date": r["date"], "week": r["week"], "activities": r["activities"]})
                 for r in records],
        "note": f"The logbook has week tables up to Week {weeks}; later dates have no rows yet.",
    }


def search_records(text):
    needle = text.lower()
    today = date.today()
    matches = []
    for year, month in months_between(FIRST_DAY, today):
        try:
            records = sheets.read_month(year, month)
        except Exception:
            continue
        for r in records:
            fields = (r["tasks"], r["challenges"], r["learnings"], r["next_steps"])
            if any(needle in field.lower() for field in fields):
                matches.append(compact(r))
    return {"matches": matches[:20], "total": len(matches)}


def audit():
    today = date.today()
    sheet_findings, sheet_records = audit_module.audit_sheet(today)
    logbook_findings, logbook_records = audit_module.audit_logbook(today)
    findings = (sheet_findings + logbook_findings
                + audit_module.check_consistency(sheet_records, logbook_records, today))
    return {"findings": findings, "total": len(findings)}
