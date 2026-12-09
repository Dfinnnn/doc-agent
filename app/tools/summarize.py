"""The summarize command: a summary of the work log for a project, a month or a date range."""

from datetime import date

from app.integrations import sheets
from app.llm.draft import summarize_days
from app.tools.proposals import context_llm
from app.tools.common import SHEET_TEXT_FIELDS, months_between, parse_range
from app.validation.checks import FIRST_DAY


SUMMARY_FIELDS = ["mode", "tasks", "challenges", "learnings", "next_steps"]


def summarize(scope, project=None, month=None, year=None, date_from=None, date_to=None):
    """Summarize the work log for a project, a month or a date range."""
    today = date.today()
    if scope == "project":
        if not project:
            raise ValueError("project is needed for a project summary")
        needle, days = project.lower(), []
        for y, m in months_between(FIRST_DAY, today):
            try:
                records = sheets.read_month(y, m)
            except Exception:
                continue
            days += [r for r in records
                     if any(needle in r[f].lower() for f in SHEET_TEXT_FIELDS)]
        label = f"project '{project}'"
    elif scope == "month":
        if not month:
            raise ValueError("month is needed for a month summary")
        year = year or (today.year if month <= today.month else today.year - 1)
        days = sheets.read_month(year, month)
        label = sheets.tab_name(year, month)
    elif scope == "range":
        start, end = parse_range(date_from, date_to)
        days = []
        for y, m in months_between(start, end):
            days += [r for r in sheets.read_month(y, m) if start <= r["date"] <= end]
        label = f"{date_from} to {date_to}"
    else:
        raise ValueError("scope must be 'project', 'month' or 'range'")

    days = [{"date": f"{r['date']:%d/%m}", **{f: r[f] for f in SUMMARY_FIELDS if r[f]}}
            for r in days if r["tasks"]]
    if not days:
        return {"scope": label, "summary": "", "days_used": 0,
                "note": "No work-log days with tasks match this."}
    return {"scope": label, "days_used": len(days), "summary": summarize_days(label, days, context_llm())}
