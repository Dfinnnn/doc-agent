"""What a proposed change would do, as data for the web page's cards and as lines for
the terminal. Nothing is written here."""

from app.agent.approval.operations import SHEET_FIELDS, current_value
from app.errors import explain
from app.reports.citations import SUGGESTION_MARK


def indent(text, width=13):
    """Line up multi-line text under the first line in the preview."""
    return str(text).replace("\n", "\n" + " " * width)


def preview_data(op, snapshot=None):
    """What one operation would change, as data: the terminal prints it (describe),
    the web page draws it as a card. Pass the same snapshot for every operation of
    one preview, so each document is read once, not once per change.

    Returns {"fields": [{"name", "old", "new"}], "kept": [field names left as is],
             "note": extra text or None}.
    """
    proposal = op["proposal"]
    data = {"fields": [], "kept": [], "note": None}
    if op["kind"] == "sheet_row":
        try:
            before = current_value(op, snapshot)
        except Exception as error:  # e.g. the tab does not exist yet
            before, data["note"] = {}, f"cannot read the current row: {explain(error)}"
        for field in SHEET_FIELDS:
            if field not in proposal or before.get(field, "") == proposal[field]:
                data["kept"].append(field)  # not changed by this operation
            else:
                data["fields"].append({"name": field, "old": before.get(field, ""),
                                       "new": proposal[field],
                                       "suggested": field in proposal.get("suggested", [])})
    elif op["kind"] == "logbook_entry":
        try:
            old = current_value(op, snapshot)["activities"]
        except Exception:
            old, data["note"] = "", "no row yet"
        mark = "• " if proposal.get("bullets", True) else ""
        data["fields"].append({"name": "activities", "old": old,
                               "new": "\n".join(f"{mark}{a}" for a in proposal["activities"])})
    elif op["kind"] == "record":  # a new record: nothing before it, nothing in a document
        data["note"] = f"from {proposal['sheet_row']}"
        for field in SHEET_FIELDS:
            if proposal.get(field):
                data["fields"].append({"name": field, "old": "", "new": proposal[field]})
            else:
                data["kept"].append(field)
    elif op["kind"] == "report":  # a new file: its sections and points, each with its issues
        data["note"] = (f"new report, {proposal['label']}: {proposal['days_used']} days of "
                        "records; saved as a new file in 'doc-agent reports'")
        data["sections"] = proposal["sections"]
    elif op["kind"] == "week_table":
        data["note"] = f"add table: {proposal['header']}"
    elif op["kind"] == "month_tab":
        data["note"] = f"add tab: {op['target']}"
    elif op["kind"] == "setting":
        data["fields"].append({"name": proposal["setting"], "old": proposal["old"],
                               "new": proposal["new"]})
    return data


def first_draft(op):
    """The draft as first proposed, if a refine (or an unticked suggestion) changed it
    since: {field: text}, only the fields that differ now. None if it never changed."""
    first = op.get("first_proposal")
    if not first:
        return None
    if op["kind"] == "logbook_entry":
        first, now = ({"activities": "\n".join(p.get("activities", []))}
                      for p in (first, op["proposal"]))
    else:
        now = op["proposal"]
    changed = {field: first.get(field, "") for field in SHEET_FIELDS + ["activities"]
               if field in first and first.get(field) != now.get(field)}
    return changed or None


def report_lines(sections):
    """A report's sections and points for the terminal, each point with its issues."""
    lines = []
    for section in sections:
        lines.append(f"     {section['number']}. {section['title']}")
        for group in section["groups"]:
            if group["heading"]:
                lines.append(f"        {group['heading']}")
            for point in group["points"]:
                mark = f"  [{SUGGESTION_MARK}]" if point.get("suggested") else ""
                lines.append(f"        - {point['text']}{mark}")
                lines += [f"          [{i['severity']}] {i['text']}" for i in point["issues"]]
        if section["blank"]:
            lines.append(f"        {section['blank']}")
    return lines


def describe(op, snapshot=None):
    """A short preview of one operation for the terminal: before -> after and its issues."""
    lines = [f" #{op['id']}  {op['kind']}  {op['target']}"]
    data = preview_data(op, snapshot)
    if op["kind"] == "sheet_row":
        if data["note"]:
            lines.append(f"     ({data['note']})")
        for field in data["fields"]:
            lines.append(f"     {field['name']}: {indent(field['old'] or '(empty)')}")
            lines.append(f"       ->  {indent(field['new'] or '(empty)')}")
        if data["kept"]:
            lines.append(f"     kept as is: {', '.join(data['kept'])}")
    elif op["kind"] == "record":
        lines.append(f"     new record, {data['note']}")
        for field in data["fields"]:
            lines.append(f"     {field['name']}: {indent(field['new'])}")
    elif op["kind"] == "logbook_entry":
        field = data["fields"][0]
        before = "(no row yet)" if data["note"] else field["old"].replace("\n", " | ") or "(empty)"
        lines.append(f"     before: {before}")
        lines.append("     after:  " + indent(field["new"]))
    elif op["kind"] in ("week_table", "month_tab"):
        lines.append(f"     {data['note']}")
    elif op["kind"] == "report":
        lines.append(f"     {data['note']}")
        lines += report_lines(data["sections"])
    elif op["kind"] == "setting":
        field = data["fields"][0]
        scope = "new and existing entries" if op["proposal"]["apply_to"] == "all" else "new entries"
        lines.append(f"     {field['name']}: {field['old']}  ->  {field['new']}  ({scope})")
    for field, text in (first_draft(op) or {}).items():
        lines.append(f"     first draft {field}: {indent(text or '(empty)', 18)}")
    for found in op["issues"]:
        lines.append(f"     [{found['severity']}] {found['text']}")
    return "\n".join(lines)
