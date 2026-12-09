"""The agent's tool list: each tool's schema (what the LLM reads), the Python function
that runs it, and its access mark.

access: "read" (changes nothing) or "propose" (saves a change for the user to approve).
For now the mark is information only: every tool is still offered to the model.
Enforcing it in code (rule R13: the model gets only the tools it may use) comes later.
"""

import json

from app.errors import explain
from app.integrations import sheets
from app.tools.change_setting import change_setting
from app.tools.import_records import import_records
from app.tools.log_update import log_update
from app.tools.reads import audit, read_logbook, read_sheet, search_records
from app.tools.refine_entry import refine_entry
from app.tools.report import report
from app.tools.summarize import summarize
from app.tools.sync import sync
from app.tools.write_tools import (
    add_week_table, create_month_tab, write_logbook_entries, write_sheet_rows,
)


DATE_PARAM = {"type": "string", "description": "Date as dd/mm/yyyy"}


TIME_PARAM = {"type": "string", "description": "Time as HH:MM (24h)"}


TOOLS = {
    "change_setting": {
        "function": change_setting,
        "access": "propose",
        "description": "Propose changing a logbook format setting: font_name, font_size, "
                       "date_align (left/center/right), leave_wording, public_holiday_wording, "
                       "or signed_up_to_week (the last week the supervisor signed, e.g. 12). "
                       "apply_to: 'future' (new entries only) or 'all' (also reformat existing "
                       "entries). The app also asks the user to confirm this at approval.",
        "parameters": {
            "setting": {"type": "string", "enum": ["font_name", "font_size", "date_align",
                                                   "leave_wording", "public_holiday_wording",
                                                   "signed_up_to_week"]},
            "value": {"type": "string"},
            "apply_to": {"type": "string", "enum": ["future", "all"]},
        },
        "required": ["setting", "value"],
    },
    "summarize": {
        "function": summarize,
        "access": "read",
        "description": "Summarize the work log for a project (all days that mention it), a "
                       "month, or a date range. Returns a summary built only from the entries, "
                       "with the dates each point comes from. Show it to the user as it is.",
        "parameters": {
            "scope": {"type": "string", "enum": ["project", "month", "range"]},
            "project": {"type": "string", "description": "Project or client name (scope=project)"},
            "month": {"type": "integer", "description": "1-12 (scope=month)"},
            "year": {"type": "integer", "description": "Year (scope=month, optional)"},
            "date_from": {**DATE_PARAM, "description": "Start date (scope=range)"},
            "date_to": {**DATE_PARAM, "description": "End date (scope=range)"},
        },
        "required": ["scope"],
    },
    "report": {
        "function": report,
        "access": "propose",
        "description": "Draft a weekly, monthly or final internship report from the app's "
                       "records, as a new .docx. Every point cites its dates. The app shows "
                       "it for approval before saving. kind=weekly needs week; kind=monthly "
                       "needs month and year; kind=final needs week_from and week_to "
                       "(e.g. Weeks 1 to 16).",
        "parameters": {
            "kind": {"type": "string", "enum": ["weekly", "monthly", "final"]},
            "week": {"type": "integer", "description": "Week number (kind=weekly)"},
            "month": {"type": "integer", "description": "1-12 (kind=monthly)"},
            "year": {"type": "integer", "description": "Year (kind=monthly)"},
            "week_from": {"type": "integer", "description": "First week (kind=final)"},
            "week_to": {"type": "integer", "description": "Last week (kind=final)"},
        },
        "required": ["kind"],
    },
    "refine_entry": {
        "function": refine_entry,
        "access": "propose",
        "description": "Rewrite EXISTING entries in the work log ('sheet') or the logbook "
                       "('logbook') for one date or a date range, following the user's instruction (e.g. "
                       "'more detailed', 'shorter', 'mention the CIMB samples'). The app shows "
                       "old vs new for approval; the old text is kept for undo.",
        "parameters": {"document": {"type": "string", "enum": ["sheet", "logbook"]},
                       "day": DATE_PARAM,
                       "day_to": {**DATE_PARAM, "description": "End date, to refine every "
                                  "entry in a range (optional)"},
                       "instruction": {"type": "string", "description": "What to change"}},
        "required": ["document", "day", "instruction"],
    },
    "sync": {
        "function": sync,
        "access": "propose",
        "description": "Copy work-log days into the logbook where the logbook has no entry: "
                       "tasks are rewritten in logbook style, Leave and Public Holiday days "
                       "get plain wording, missing week tables are added. Dates are optional "
                       "(default: from the internship start to today). The app shows "
                       "everything for approval.",
        "parameters": {"date_from": {**DATE_PARAM, "description": "Start date (optional)"},
                       "date_to": {**DATE_PARAM, "description": "End date (optional)"}},
        "required": [],
    },
    "log_update": {
        "function": log_update,
        "access": "propose",
        "description": "Log the user's work notes into BOTH the work log and the logbook. "
                       "Pass the user's notes exactly as written, all dates included; do not "
                       "rewrite them. The app drafts the entries, checks them and shows them "
                       "for approval. Use this whenever the user asks to log or record their work.",
        "parameters": {"notes": {"type": "string", "description": "The user's notes, unchanged"}},
        "required": ["notes"],
    },
    "read_sheet": {
        "function": read_sheet,
        "access": "read",
        "description": "Read the company work log (Google Sheet) for a date or date range. "
                       "Returns each day's times, mode, tasks, challenges, learnings and next steps.",
        "parameters": {"date_from": DATE_PARAM,
                       "date_to": {**DATE_PARAM, "description": "End date (optional, inclusive)"}},
        "required": ["date_from"],
    },
    "read_logbook": {
        "function": read_logbook,
        "access": "read",
        "description": "Read the university logbook (.docx) entries for a date or date range.",
        "parameters": {"date_from": DATE_PARAM,
                       "date_to": {**DATE_PARAM, "description": "End date (optional, inclusive)"}},
        "required": ["date_from"],
    },
    "search_records": {
        "function": search_records,
        "access": "read",
        "description": "Find days in the app's records (or the work log, if there are no "
                       "records yet) whose tasks, challenges, learnings or next steps mention "
                       "a word or phrase (e.g. a project or client name). The reply says "
                       "which source was used.",
        "parameters": {"text": {"type": "string", "description": "Word or phrase to look for"}},
        "required": ["text"],
    },
    "audit": {
        "function": audit,
        "access": "read",
        "description": "Run all rule-based checks on both documents and return the findings.",
        "parameters": {},
        "required": [],
    },
    "write_sheet_rows": {
        "function": write_sheet_rows,
        "access": "propose",
        "description": "Propose filling one or more days in the work log. Does not write: "
                       "returns the proposal and any issues for the user to approve.",
        "parameters": {"rows": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "date": DATE_PARAM, "clock_in": TIME_PARAM, "clock_out": TIME_PARAM,
                "break_time": TIME_PARAM,
                "mode": {"type": "string", "enum": sheets.PROFILE["modes"]},
                "tasks": {"type": "string"}, "challenges": {"type": "string"},
                "learnings": {"type": "string"}, "next_steps": {"type": "string"},
            },
            "required": ["date", "clock_in", "clock_out", "break_time", "mode", "tasks"],
        }}},
        "required": ["rows"],
    },
    "create_month_tab": {
        "function": create_month_tab,
        "access": "propose",
        "description": "Propose creating a new month tab in the work log. Does not write.",
        "parameters": {"year": {"type": "integer"},
                       "month": {"type": "integer", "description": "1-12"}},
        "required": ["year", "month"],
    },
    "write_logbook_entries": {
        "function": write_logbook_entries,
        "access": "propose",
        "description": "Propose writing logbook entries (one bullet per activity). Does not write.",
        "parameters": {"entries": {"type": "array", "items": {
            "type": "object",
            "properties": {"date": DATE_PARAM,
                           "activities": {"type": "array", "items": {"type": "string"}}},
            "required": ["date", "activities"],
        }}},
        "required": ["entries"],
    },
    "import_records": {
        "function": import_records,
        "access": "propose",
        "description": "One time: propose every past work-log day as a record in the app "
                       "(one change per day). Days that already have a record and empty days "
                       "are left out; rows with a bad date are listed as skipped. Does not "
                       "write the Sheet or the logbook. Tell the user the counts and the "
                       "skipped rows exactly as returned.",
        "parameters": {},
        "required": [],
    },
    "add_week_table": {
        "function": add_week_table,
        "access": "propose",
        "description": "Propose adding logbook week tables up to the given week. Does not write.",
        "parameters": {"up_to_week": {"type": "integer"}},
        "required": ["up_to_week"],
    },
}


def tool_schemas():
    """The tools in the format the LLM expects."""
    return [{"type": "function", "function": {
        "name": name, "description": tool["description"],
        "parameters": {"type": "object", "properties": tool["parameters"],
                       "required": tool["required"]},
    }} for name, tool in TOOLS.items()]


def run_tool(name, arguments):
    """Run a tool and return its result as JSON text. Errors are returned, not raised,
    so the LLM can see what went wrong and the loop keeps going."""
    if name not in TOOLS:
        return json.dumps({"error": f"Unknown tool '{name}'"})
    try:
        result = TOOLS[name]["function"](**arguments)
    except Exception as error:
        result = {"error": explain(error)}
    return json.dumps(result, ensure_ascii=False)
