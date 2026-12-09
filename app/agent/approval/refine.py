"""Rewrites waiting drafts following the user's instruction, then checks them again.
Nothing is written."""

from app.agent.approval.operations import SHEET_TEXT_FIELDS, pending_ops
from app.errors import explain, raw
from app.llm.draft import refine_text
from app.validation.checks import DRAFT_TEXT_FIELDS, check_draft_against_notes


# Issues made by check_draft_against_notes: dropped and re-checked after a refine
DRAFT_CHECK_PREFIXES = ("Possible added fact", "Possible added outcome", "First person",
                        "The notes have")


def draft_text(op):
    """The draft text of a proposal, as shown when refining (empty if it has none)."""
    proposal = op["proposal"]
    if op["kind"] == "logbook_entry":
        mark = "• " if proposal.get("bullets", True) else ""
        return "\n".join(f"{mark}{a}" for a in proposal["activities"])
    if op["kind"] == "sheet_row":
        return "\n".join(f"{f}: {proposal[f]}" for f in SHEET_TEXT_FIELDS if proposal.get(f))
    return ""


def refine_op(store, op, instruction, llm):
    """Rewrite a proposed draft following the user's instruction. Nothing is written.
    Returns a message saying what changed."""
    proposal = dict(op["proposal"])
    if op["kind"] == "sheet_row":
        fields = {f: proposal[f] for f in SHEET_TEXT_FIELDS if f in proposal}
    elif op["kind"] == "logbook_entry" and proposal.get("bullets", True):
        fields = {"activities": proposal["activities"]}
    else:
        fields = {}
    if not fields:
        return f"#{op['id']} has no draft text to refine."
    facts = proposal.get("source", "")
    new, changes = refine_text(fields, facts, instruction, llm)
    proposal.update(new)
    # Re-run the draft checks against the facts plus anything the instruction states
    draft = {f: "" for f in DRAFT_TEXT_FIELDS} | {"activities": []} | new
    found = check_draft_against_notes(f"{facts}\n{instruction}", draft)
    issues = [i for i in op["issues"]
              if not i["text"].startswith(DRAFT_CHECK_PREFIXES)]
    issues += [{"text": f["what"], "severity": "warn"} for f in found]
    store.update_proposal(op["id"], proposal, issues)
    return f"#{op['id']} refined: {changes or 'rewritten as asked'}"


def refine_ops(store, run_id, ids, instruction, record, llm, show=None):
    """Rewrite waiting drafts of a run following the user's instruction. Nothing is written.

    Returns one item per draft: {"id", "message", "before", "now", "issues"}
    (before / now are the draft text). show(item), if given, is called as each
    draft is done, so a long "r all" shows progress.
    """
    waiting = {op["id"]: op for op in pending_ops(store, run_id)}
    ids = [int(i) for i in ids]
    if not ids or not set(ids) <= set(waiting):
        raise ValueError(f"not in this preview: {sorted(set(ids) - set(waiting)) or 'none given'}; "
                         f"waiting: {sorted(waiting)}")
    items = []
    for op_id in ids:
        op = waiting[op_id]
        try:
            message = refine_op(store, op, instruction, llm)
        except Exception as error:
            message = f"#{op_id} could not be refined: {explain(error)}"
            record("error", {"operation": op_id, "error": raw(error)})
        record("refine", {"operation": op_id, "instruction": instruction, "result": message})
        new_op = store.operation(op_id)
        item = {"id": op_id, "message": message, "before": draft_text(op),
                "now": draft_text(new_op), "issues": new_op["issues"]}
        items.append(item)
        if show:
            show(item)
    return items
