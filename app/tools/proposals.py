"""Saves proposed changes for approval, with the checks every proposal gets.
Nothing here writes a document."""

from app import config
from app.integrations import logbook_docx, sheets
from app.tools.common import BLOCK, SHEET_TEXT_FIELDS, WARN, issue, parse_date


# Set by the agent loop for each user message, so proposals are saved to the store
CONTEXT = {"store": None, "run_id": None, "llm": None}


def set_context(store, run_id, llm=None):
    """Set fresh for each message: the store, the run, and the run's model gateway."""
    CONTEXT.update(store=store, run_id=run_id, llm=llm)


def context_llm():
    """The model gateway for this message. Fails loudly if none was set."""
    if CONTEXT["llm"] is None:
        raise RuntimeError("No model gateway was set for this message")
    return CONTEXT["llm"]


SHEET_VALUE_FIELDS = ["clock_in", "clock_out", "break_time", "mode"] + SHEET_TEXT_FIELDS


def empty_change_issues(kind, proposal):
    """A change that would write nothing (or only a date) can never be approved."""
    if kind == "logbook_entry" and not any(str(a).strip() for a in proposal.get("activities", [])):
        return [issue("no activities to write", BLOCK)]
    if kind == "sheet_row" and not any(proposal.get(f) for f in SHEET_VALUE_FIELDS):
        return [issue("nothing to write: no tasks, Mode or times", BLOCK)]
    return []


def logbook_order_problems():
    """order_problems() read once per run, so a sync of 60 entries reads the file once."""
    if CONTEXT.get("order_run") != CONTEXT["run_id"]:
        CONTEXT["order_problems"] = logbook_docx.order_problems()
        CONTEXT["order_run"] = CONTEXT["run_id"]
    return CONTEXT["order_problems"]


def past_last_week(kind, target, proposal):
    """A block issue for a logbook entry or week table after the profile's last week.
    The week is computed from Week 1's Monday, never read from a header."""
    if kind == "logbook_entry":
        week = logbook_docx.week_of(parse_date(target))
    elif kind == "week_table":
        week = proposal["week"]
    else:
        return []
    last = config.LOGBOOK["last_week"]
    if week > last:
        return [issue(f"Week {week} is after the logbook's last week (Week {last})", BLOCK)]
    return []


def save_proposal(kind, target, proposal, issues):
    """Save one proposed change as an operation; returns its id (None if no store)."""
    if CONTEXT["store"] is None:
        return None
    issues = issues + empty_change_issues(kind, proposal)
    if kind in ("logbook_entry", "week_table"):
        problems = logbook_order_problems()
        if problems:
            issues = issues + [issue(f"the logbook's week tables are out of order ({problems[0]}); "
                                     "fix the logbook first, see python -m app.preflight", BLOCK)]
    issues = issues + past_last_week(kind, target, proposal)
    if kind == "logbook_entry" and logbook_docx.signed_week(parse_date(target)):
        issues = issues + [issue("this week is signed: the .docx will no longer match the "
                                 "signed PDF", WARN)]
    return CONTEXT["store"].add_operation(CONTEXT["run_id"], kind, target, proposal, issues)


def propose_month_tab(year, month):
    """Propose a month's new tab, once per run (two rows in that month share it).
    Returns the operation id. Nothing is created until it is approved; ORDER
    writes it before the rows."""
    title = sheets.tab_name(year, month)
    if CONTEXT["store"]:
        for op in CONTEXT["store"].operations(CONTEXT["run_id"]):
            if op["kind"] == "month_tab" and op["target"] == title:
                return op["id"]
    return save_proposal("month_tab", title, {"year": year, "month": month}, [])


def propose_week_tables(up_to_week):
    """Propose any missing week tables up to this week (once per run). Returns op ids."""
    weeks = len(logbook_docx.find_week_tables(logbook_docx.open_logbook()))
    already = {op["proposal"]["week"] for op in CONTEXT["store"].operations(CONTEXT["run_id"])
               if op["kind"] == "week_table"} if CONTEXT["store"] else set()
    ops = []
    for week in range(weeks + 1, min(up_to_week, config.LOGBOOK["last_week"]) + 1):
        if week not in already:  # never past the last week (its entry is blocked instead)
            ops.append(save_proposal("week_table", f"Week {week}",
                                     {"week": week, "header": logbook_docx.week_header(week)}, []))
    return ops
