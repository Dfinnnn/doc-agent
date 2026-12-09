"""The approval gate: the USER (never the LLM) approves proposed changes; everything is
checked first, then the approved changes are written and their before/after values saved."""

from app.agent.approval.operations import day_of, pending_ops
from app.agent.approval.recording import save_from_write, save_import
from app.agent.approval import readback
from app.agent.approval.writing import backup_logbook, changes_logbook, execute
from app.errors import explain, raw
from app.integrations import logbook_docx
from app.reports import profile as report_profile
from app.reports.draft import leave_out, point_ids
from app.store.db import APPROVED, FAILED, MISMATCH, REJECTED, WRITTEN


def set_scope(store, op, apply_to):
    """Save the user's scope answer ("future" or "all") on a format change."""
    proposal = {**op["proposal"], "apply_to": apply_to}
    store.update_proposal(op["id"], proposal, op["issues"])
    return {**op, "proposal": proposal}


def needs_choice(op):
    """The extra question an approved operation needs before it is written:
    "scope" (format change: new entries only, or also existing ones),
    "conflict" (the date already has content: overwrite / append / skip), or None."""
    if any(i["severity"] == "block" for i in op["issues"]):
        return None  # it will not be written anyway
    if op["kind"] == "setting" and op["target"] != "signed_up_to_week":
        return "scope"  # the scope says: always ask this for a format change
    # A refine of an existing entry is an intended overwrite: no need to ask again
    if not op["proposal"].get("overwrite") and any(i["severity"] == "conflict"
                                                   for i in op["issues"]):
        return "conflict"
    return None


CHOICES = {"scope": ("future", "all"), "conflict": ("overwrite", "append", "skip")}


# Changes that save the .docx (a setting may reformat existing entries)
LOGBOOK_KINDS = ("logbook_entry", "week_table", "setting")


def blocked(op):
    return any(i["severity"] == "block" for i in op["issues"])


def check_logbook_plan(approved):
    """Raise ValueError (nothing written yet) if the approved logbook changes can't
    land in the right week: tables out of order, week tables skipped, or an entry
    whose week table neither exists nor is approved."""
    tables = sorted(op["proposal"]["week"] for op in approved if op["kind"] == "week_table")
    entries = [op for op in approved if op["kind"] == "logbook_entry"]
    if not tables and not entries:
        return
    problems = logbook_docx.order_problems()
    if problems:
        raise ValueError("Nothing was written. The logbook's week tables are out of order: "
                         f"{problems[0]}. Run 'python -m app.preflight' to see them all, "
                         "fix the logbook, then try again.")
    have = logbook_docx.week_count()
    if tables and tables != list(range(have + 1, have + 1 + len(tables))):
        raise ValueError(f"Nothing was written. The logbook has {have} week tables, so the "
                         f"next one to add is Week {have + 1}; tick the week tables in order "
                         "without skipping one.")
    last = have + len(tables)
    for op in entries:
        week = logbook_docx.week_of(day_of(op))
        if week > last:
            raise ValueError(f"Nothing was written. #{op['id']} ({op['target']}) needs the "
                             f"Week {week} table: tick that week table too, or untick "
                             f"#{op['id']}.")


def save_record(store, op, record):
    """Save one approved import day. Returns its result line, which says plainly
    whether this day was saved."""
    store.update_operation(op["id"], APPROVED)
    try:
        version = save_import(store.conn, op)
    except Exception as error:
        store.update_operation(op["id"], FAILED, error=raw(error))
        record("record_failed", {"operation": op["id"], "error": raw(error)})
        return f"#{op['id']} record {op['target']} FAILED, not saved: {explain(error)}"
    store.update_operation(op["id"], WRITTEN, before=None, after={"version": version})
    record("record_saved", {"operation": op["id"], "version": version})
    return f"#{op['id']} record {op['target']} saved"


def decide(store, run_id, chosen, choices, record, answer=None, omit=None):
    """Write the approved operations of a run and reject the rest.

    chosen:  the ids to write.
    choices: {id: answer} for each approved operation that needs_choice():
             "future" / "all" for a format change (missing = keep what was proposed),
             "overwrite" / "append" / "skip" for a conflict (required).
    omit:    {id: [field names]}: suggested Sheet fields the user unticked; they are
             left out of the write (only fields marked as suggestions can be omitted).
             For a report: {id: [point ids]}, points left out; the rest is checked again,
             and the report can be saved only if every remaining point passes.
    Everything is checked before anything is written, so a bad request writes nothing.
    Returns one line per operation saying what happened (empty if none were waiting).
    """
    ops = pending_ops(store, run_id)
    if not ops:
        return []
    ids = {op["id"] for op in ops}
    chosen = {int(i) for i in chosen}
    choices = {int(k): v for k, v in (choices or {}).items()}  # JSON keys arrive as text
    omit = {int(k): list(v) for k, v in (omit or {}).items()}
    if not chosen <= ids:
        raise ValueError(f"not in this preview: {sorted(chosen - ids)}; waiting: {sorted(ids)}")
    for op in ops:
        if op["kind"] == "report":
            allowed = point_ids(op["proposal"])
        else:
            allowed = op["proposal"].get("suggested", []) if op["kind"] == "sheet_row" else []
        wrong = [f for f in omit.get(op["id"], []) if f not in allowed]
        if wrong and op["kind"] == "report":
            raise ValueError(f"#{op['id']}: not points of this report: {', '.join(wrong)}")
        if wrong:
            raise ValueError(f"#{op['id']}: only suggested fields can be left out, not {', '.join(wrong)}")
    for op in ops:
        question = needs_choice(op) if op["id"] in chosen else None
        given = choices.get(op["id"])
        if question == "conflict" and given is None:
            raise ValueError(f"#{op['id']} already has content: choose overwrite, append or skip")
        if question and given is not None and given not in CHOICES[question]:
            raise ValueError(f"#{op['id']}: '{given}' is not one of {', '.join(CHOICES[question])}")
    # The logbook open in Word would fail halfway (Sheet rows written, logbook not):
    # check before the first write, so a locked file means nothing is written at all
    if any(op["id"] in chosen and op["kind"] in LOGBOOK_KINDS for op in ops):
        try:
            logbook_docx.check_writable()
        except OSError as error:
            raise ValueError(f"Nothing was written. {explain(error)}") from error
        check_logbook_plan([op for op in ops if op["id"] in chosen and not blocked(op)])
    record("decision", {"answer": answer, "approved": sorted(chosen), "choices": choices,
                        "omitted": omit})
    for op in ops:  # leave out the unticked suggestions before anything is written
        if op["id"] in chosen and omit.get(op["id"]) and op["kind"] == "report":
            # Points are only left out, never edited; what is left is checked again
            proposal, issues = leave_out(store.conn, op["proposal"], omit[op["id"]],
                                         report_profile.load())
            store.update_proposal(op["id"], proposal, issues)
            op["proposal"], op["issues"] = proposal, issues
        elif op["id"] in chosen and omit.get(op["id"]):
            proposal = {k: v for k, v in op["proposal"].items() if k not in omit[op["id"]]}
            proposal["suggested"] = [f for f in proposal.get("suggested", [])
                                     if f not in omit[op["id"]]]
            store.update_proposal(op["id"], proposal, op["issues"])
            op["proposal"] = proposal

    results = []
    backups = {}  # one logbook backup for this whole approval
    for op in ops:
        if op["id"] not in chosen:
            store.update_operation(op["id"], REJECTED)
            results.append(f"#{op['id']} rejected, not written")
            continue
        if any(i["severity"] == "block" for i in op["issues"]):
            store.update_operation(op["id"], REJECTED, error="blocked: cannot be approved")
            results.append(f"#{op['id']} skipped: it has a block issue")
            continue
        question = needs_choice(op)
        if question == "scope":
            op = set_scope(store, op, choices.get(op["id"], op["proposal"]["apply_to"]))
        choice = "overwrite" if op["proposal"].get("overwrite") else "write"
        if question == "conflict":
            choice = choices[op["id"]]
            if choice == "skip":
                store.update_operation(op["id"], REJECTED, error="skipped by user")
                results.append(f"#{op['id']} skipped by you, not written")
                continue
        if changes_logbook(op):
            try:
                backup_logbook(backups, record)
            except Exception as error:  # no backup, no logbook write
                store.update_operation(op["id"], FAILED, error=f"no backup: {raw(error)}")
                record("write_failed", {"operation": op["id"], "error": f"no backup: {raw(error)}"})
                results.append(f"#{op['id']} FAILED, nothing written: the logbook backup could "
                               f"not be made ({explain(error)})")
                continue
        if op["kind"] == "record":  # only the app's record store, no document
            results.append(save_record(store, op, record))
            continue
        store.update_operation(op["id"], APPROVED)
        try:
            before, after = execute(op, choice)
        except Exception as error:
            store.update_operation(op["id"], FAILED, error=raw(error))
            record("write_failed", {"operation": op["id"], "error": raw(error)})
            results.append(f"#{op['id']} FAILED, nothing confirmed: {explain(error)}")
            continue
        # P3: "written" only when the document reads back as meant. "after" is
        # always the real read-back, so undo's safety check works either way.
        if op["kind"] in ("sheet_row", "logbook_entry"):
            meant = readback.intended(op, choice, before, logbook_docx.DATE_FORMAT)
            found = readback.differences(op["kind"], meant, after)
            if found:
                reason = "written, but " + "; ".join(found)
                store.update_operation(op["id"], MISMATCH, before=before, after=after, error=reason)
                record("write_mismatch", {"operation": op["id"], "choice": choice,
                                          "before": before, "after": after, "differences": found})
                line = (f"#{op['id']} {op['kind']} {op['target']} {reason}. Check it in the "
                        f"document; undo is possible.")
                if op["kind"] == "sheet_row":
                    line += " The day's record was NOT saved, because the write read back differently."
                results.append(line)
                continue
        store.update_operation(op["id"], WRITTEN, before=before, after=after)
        record("write", {"operation": op["id"], "choice": choice, "before": before, "after": after})
        line = f"#{op['id']} {op['kind']} {op['target']} written ({choice})"
        if op["kind"] == "report":
            line += f" as {after['path']}"
        if op["kind"] == "sheet_row":
            try:
                version = save_from_write(store.conn, op, after)
                record("record_saved", {"operation": op["id"], "version": version})
            except Exception as error:  # the Sheet has it; the app's record does not
                record("record_failed", {"operation": op["id"], "error": raw(error)})
                line += f", but the day's record was NOT saved: {explain(error)}"
        results.append(line)
    return results
