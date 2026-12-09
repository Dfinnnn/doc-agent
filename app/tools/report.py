"""The report command: drafts a weekly, monthly or final report from the app's records
and proposes saving it as a new .docx. Nothing is saved until the user approves."""

from app.reports import period as periods
from app.reports import profile as report_profile
from app.reports.draft import draft_report
from app.tools.proposals import CONTEXT, context_llm, save_proposal


def report_period(kind, week=None, month=None, year=None, week_from=None, week_to=None):
    if kind == "weekly":
        if not week:
            raise ValueError("week is needed for a weekly report")
        return periods.week(week)
    if kind == "monthly":
        if not month or not year:
            raise ValueError("month and year are needed for a monthly report")
        return periods.month(year, month)
    if kind == "final":
        if not week_from or not week_to:
            raise ValueError("week_from and week_to are needed for a final report")
        return periods.weeks(week_from, week_to)
    raise ValueError("kind must be 'weekly', 'monthly' or 'final'")


def report(kind, week=None, month=None, year=None, week_from=None, week_to=None):
    """Draft a report from the records and propose saving it. Returns a short summary."""
    if CONTEXT["store"] is None:
        raise RuntimeError("No store was set for this message")
    period = report_period(kind, week, month, year, week_from, week_to)
    draft, issues = draft_report(CONTEXT["store"].conn, context_llm(), period,
                                 report_profile.load())
    op_id = save_proposal("report", period.label, draft, issues)
    points = sum(len(g["points"]) for s in draft["sections"] for g in s["groups"])
    return {"operation": op_id, "report": f"{kind} report, {period.label}",
            "days_used": draft["days_used"], "points": points,
            "issues": [i["text"] for i in issues],
            "note": "Shown for approval; nothing is saved until the user approves."}
