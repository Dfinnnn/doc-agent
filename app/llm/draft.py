"""Rough notes in, a structured draft entry out.

The LLM decides the wording and which field each fact goes in;
the code checks the result before anything uses it.
"""

import calendar
import json
import re
import sys
from datetime import date

from app.llm.gateway import Gateway

# Field name -> expected type. Sheet fields are text; logbook activities and
# missing are lists of short strings.
DRAFT_FIELDS = {
    "tasks": str,
    "challenges": str,
    "learnings": str,
    "next_steps": str,
    "activities": list,
    "missing": list,
}

SYSTEM_PROMPT = """You turn an intern's rough work notes into a draft log entry.

Reply with JSON only, with exactly these keys:
- "tasks": what was done. Formal and concise; one sentence per task, separated by "\\n".
- "challenges": problems faced. Same style.
- "learnings": what was learned. Same style.
- "next_steps": what comes next. Same style.
- "activities": a list of short, plain, direct sentences for a university logbook,
  one per task (no bullet characters).
- "missing": a list of the field names above that the notes give no information for.

Rules:
- Use only facts stated in the notes. Rewording is allowed; new facts are not.
- Never invent activities, causes, results, tools or learnings.
- If the notes say nothing for a field, set it to "" (or [] for lists) and add its
  name to "missing". Do not guess.
"""


def check_draft(data):
    """Return the draft if every field is present with the right type; otherwise raise."""
    problems = []
    for field, expected in DRAFT_FIELDS.items():
        if field not in data:
            problems.append(f"'{field}' is missing")
        elif not isinstance(data[field], expected):
            problems.append(f"'{field}' should be {expected.__name__}, got {type(data[field]).__name__}")
        elif expected is list and not all(isinstance(item, str) for item in data[field]):
            problems.append(f"'{field}' should only contain text")
    if problems:
        raise ValueError("The draft is not usable: " + "; ".join(problems))
    # Keep only our fields, in our order (ignore anything extra the model added)
    return {field: data[field] for field in DRAFT_FIELDS}


def draft_entry(notes, llm=None):
    """Ask the LLM for a draft from rough notes, then check it."""
    llm = llm or Gateway.from_config()
    return check_draft(llm.chat_json(SYSTEM_PROMPT, notes, step="draft_entry"))


LOG_UPDATE_PROMPT = """You turn an intern's rough work notes into log entries, one per date.
Today is {today}. Dates in the notes are dd/mm (day first). Notes with no date are for today.

Reply with JSON only: {{"days": [ {{
  "date": "dd/mm" for the date in the notes (e.g. "10th November" -> "10/11"; add
          "/yyyy" only if the notes give a year),
  "source_notes": the exact lines of the notes for this date, copied unchanged,
  "tasks": Sheet style (formal, precise). Every task in the notes becomes its own
           line, separated by "\n". Name the project, client or system the notes
           mention. Never merge or drop tasks.,
  "challenges": same style: problems or difficulties the notes state or imply
                (e.g. "not my familiar part", "finding a backup if the LLM is dead"),
  "learnings": same style: what the notes say was learned or understood,
  "next_steps": same style: what the notes say comes next (e.g. "will proceed
                tomorrow", "will try fixing on 11 November"),
  "suggested": for a work day, "challenges", "learnings" and "next_steps" are never
               left empty. If the notes give nothing for one of them, write ONE short
               sentence inferred from that day's tasks (a likely challenge, what the
               work taught, the natural next step) and list that field name here.
               Never list a field whose text comes from the notes. [] if none.,
  "activities": logbook style (plain, direct): a list with one entry per task,
                same facts as "tasks",
  "mode": one of WFO, WFH, Leave, Medical Leave, Public Holidays ONLY if the notes say it, else "",
  "clock_in", "clock_out", "break_time": "HH:MM" ONLY if the notes give them, else "",
  "missing": names of the fields above the notes give no information for
}} ] }}

{facts_rules}
- If the notes do not state something, leave that field "" (or []) and list it in "missing".
- One exception to the rules above: a field listed in "suggested" is a labelled
  suggestion the user reviews before it is written, so it may infer from the day's
  tasks. Keep it short and plausible; never put suggested content in "tasks" or
  "activities", which keep to the notes only.
"""

SUGGESTIBLE = ("challenges", "learnings", "next_steps")

# Shared by the log update, sync and refine prompts: what a draft may say
FACTS_RULES = """Rules:
- Use only facts in the source (the notes, the work log, or the given facts).
  Rewording is allowed; new facts are not: no new tools, results, causes,
  numbers, people, purposes or details.
- Length follows the facts. One sentence per task; add a second sentence only
  if it carries another fact from the source (for whom, which system, why).
  Never add a sentence that only states a purpose, benefit or result.
- Do not say that something was successful, verified, ensured, enabled,
  improved or worked correctly unless the notes say so.
- No first person: never "I", "me", "my", "we" or "our". Start each task with
  a past-tense verb ("Implemented...", "Fixed...", "Continued...").

Example. Notes: "fixing the OCR bug in system A"
  Good: "Fixed the OCR bug in system A."
  Bad:  "I successfully fixed the OCR bug in system A, ensuring accurate text
         extraction." (first person, and "successfully" / "ensuring accurate
         text extraction" are not in the notes)"""

TIME_FIELDS = ["clock_in", "clock_out", "break_time"]


MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
MONTHS |= {name.lower(): number for number, name in enumerate(calendar.month_abbr) if name}
# "10th November", "10 Nov 2026", "November 10th" (only real month names count)
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
WORD_DATE = re.compile(rf"(?i)\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\b\.?(?:,?\s+(\d{{4}}))?"
                       rf"|\b({_MONTH})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?")


def word_dates(text):
    """(day, month, year or None) for every date written with a month name."""
    found = []
    for m in WORD_DATE.finditer(text):
        day, month, year = (m.group(1), m.group(2), m.group(3)) if m.group(1) else \
                           (m.group(5), m.group(4), m.group(6))
        if month.lower() in MONTHS:
            found.append((int(day), MONTHS[month.lower()], int(year) if year else None))
    return found


def resolve_date(text, today):
    """"21/10" or "21st October" -> the most recent such date not after today
    (code decides the year unless it is given)."""
    text = text.strip()
    words = word_dates(text)
    if words:
        day, month, year = words[0]
        parts = [day, month] + ([year] if year else [])
    else:
        parts = [int(p) for p in text.split("/")]
    if len(parts) == 3:
        return date(parts[2], parts[1], parts[0])
    day, month = parts
    candidate = date(today.year, month, day)
    return candidate if candidate <= today else date(today.year - 1, month, day)


def draft_log_update(notes, today, llm=None):
    """Draft one entry per date from rough notes. Returns a list of checked day drafts."""
    llm = llm or Gateway.from_config()
    prompt = LOG_UPDATE_PROMPT.format(today=f"{today:%A %d/%m/%Y}", facts_rules=FACTS_RULES)
    reply = llm.chat_json(prompt, notes, step="draft_log_update")
    days = reply.get("days")
    if not isinstance(days, list) or not days:
        raise ValueError("The draft has no days in it")
    drafts = []
    for day in days:
        draft = check_draft(day)  # same field and type checks as a single draft
        extra = {field: str(day.get(field) or "") for field in ["source_notes", "mode", *TIME_FIELDS]}
        try:
            extra["date"] = f"{resolve_date(str(day.get('date', '')), today):%d/%m/%Y}"
        except (ValueError, TypeError):
            raise ValueError(f"The draft has an unreadable date: {day.get('date')!r}")
        for field in ("tasks", "challenges", "learnings", "next_steps"):
            draft[field] = re.sub(r"\n\s*\n+", "\n", draft[field]).strip()  # no blank lines
        # Code decides what counts as a suggestion: only these three fields, only if filled
        listed = day.get("suggested") if isinstance(day.get("suggested"), list) else []
        draft["suggested"] = [f for f in SUGGESTIBLE if f in listed and draft[f]]
        drafts.append({**extra, **draft})
    return drafts


SYNC_PROMPT = """You rewrite company work-log entries for a university logbook.

You get JSON {"days": [{"date": "dd/mm/yyyy", "tasks": "..."}]}. For each day, rewrite
"tasks" in plain, direct logbook style: a list with one entry per task (each line of
"tasks" is one task). Keep exactly the same facts; never merge or drop tasks.

Reply with JSON only: {"days": [{"date": "dd/mm/yyyy", "activities": ["...", "..."]}]}

"""


def draft_sync(days, llm=None):
    """Rewrite Sheet tasks in logbook style. days: [{"date", "tasks"}].
    Returns {date: [activities]} for the days the model answered correctly."""
    llm = llm or Gateway.from_config()
    reply = llm.chat_json(SYNC_PROMPT + FACTS_RULES, json.dumps({"days": days}, ensure_ascii=False),
                         step="draft_sync")
    out = {}
    for day in reply.get("days", []):
        activities = day.get("activities") if isinstance(day, dict) else None
        if isinstance(activities, list) and all(isinstance(a, str) for a in activities):
            out[str(day.get("date"))] = [a for a in activities if a.strip()]
    return out


REFINE_PROMPT = """You refine an intern's log entry following the user's instruction.

You get JSON {"fields": {...}, "facts": "...", "instruction": "..."}.
"fields" is the current text; "facts" is what the entry is based on (notes or the
work log). Rewrite only what the instruction asks; keep the same keys and types
("activities" stays a list with one entry per task).

Facts may also come from the instruction itself (e.g. "add that I was unfamiliar
with the format"). Never drop tasks unless told to.

Reply with JSON only: {"fields": {...same keys...}, "changes": "one or two sentences: what you changed and why"}

"""


def refine_text(fields, facts, instruction, llm=None):
    """Rewrite some fields following an instruction. Returns (new fields, changes)."""
    llm = llm or Gateway.from_config()
    reply = llm.chat_json(REFINE_PROMPT + FACTS_RULES, json.dumps(
        {"fields": fields, "facts": facts, "instruction": instruction}, ensure_ascii=False),
        step="refine")
    new = reply.get("fields")
    if not isinstance(new, dict) or set(new) != set(fields):
        raise ValueError("The refined draft does not have the same fields")
    for key, value in new.items():
        if not isinstance(value, type(fields[key])):
            raise ValueError(f"The refined '{key}' has the wrong type")
    if "activities" in new:
        new["activities"] = [a for a in new["activities"] if a.strip()]
    return new, str(reply.get("changes", ""))


SUMMARY_PROMPT = """You summarize an intern's work-log entries.

You get JSON {"scope": "...", "days": [{"date", "mode", "tasks", "challenges", "learnings", "next_steps"}]}.
Write a short, clear summary (a few short paragraphs or bullet groups by project/theme).
If the scope is a project, summarize only the work on that project and leave out
other work done on the same days.

Rules: use only what the entries say; never add results, tools, numbers or details.
After each point, give the dates it comes from in brackets, e.g. (02/10, 05/10).

Reply with the summary text only (plain text, no JSON).
"""


def summarize_days(scope, days, llm=None):
    """Summarize work-log days (dicts with date and text fields) using only their content."""
    llm = llm or Gateway.from_config()
    # Plain text, not JSON: a long summary is easy to break when it has to be escaped
    reply = llm.chat_tools([
        {"role": "system", "content": SUMMARY_PROMPT},
        {"role": "user", "content": json.dumps({"scope": scope, "days": days}, ensure_ascii=False)},
    ], tools=None, step="summarize")
    summary = (reply["content"] or "").strip()
    if not summary:
        raise ValueError("The summary came back empty")
    return summary


if __name__ == "__main__":
    # Usage: python -m app.llm.draft "rough notes about the day"
    draft = draft_entry(sys.argv[1])
    for field, value in draft.items():
        print(f"\n{field}:")
        if isinstance(value, list):
            for item in value:
                print(f"  - {item}")
        else:
            print("  " + value.replace("\n", "\n  "))
