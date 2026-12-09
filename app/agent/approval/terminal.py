"""The terminal's side of approval: the printed preview, the questions it asks, and the
activity log as text. The web page uses the same decide / refine code through the API."""

import re

from app.agent.approval.decision import decide, needs_choice
from app.agent.approval.operations import pending_ops
from app.agent.approval.preview import describe, indent
from app.agent.approval.refine import refine_ops
from app.agent.snapshot import Snapshot


def ask_scope(op, input_fn):
    """Ask whether a format change is for new entries only or also existing ones.
    Returns "future" or "all"."""
    proposal = op["proposal"]
    current = "f" if proposal["apply_to"] == "future" else "a"
    while True:
        answer = input_fn(f"   #{op['id']} {proposal['setting']} -> {proposal['new']}: "
                          f"(f) new entries only / (a) also reformat existing entries "
                          f"[Enter = {current}]? ").strip().lower() or current
        if answer in ("f", "a"):
            return "future" if answer == "f" else "all"


def ask_choice(op, input_fn):
    """For a conflict: overwrite, append or skip."""
    while True:
        answer = input_fn(f"   #{op['id']} {op['target']} already has content: "
                          f"(o)verwrite / (a)ppend / (s)kip? ").strip().lower()
        if answer in ("o", "a", "s"):
            return {"o": "overwrite", "a": "append", "s": "skip"}[answer]


def ask_approval(ops, input_fn):
    """Ask which operations to write. Returns (approved ids, the answer typed).

    y = all, n = none, or the #numbers shown in the preview (e.g. "1" or "1,3").
    "r 14 make it shorter" asks to refine #14 first: returns (None, (14, "make it shorter")).
    Re-asks if a number is not in the preview, so a typo never rejects silently.
    """
    ids = [op["id"] for op in ops]
    if len(ids) == 1:
        question = (f"\nApprove #{ids[0]}? (y = yes, write it / n = no / "
                    f"r = refine it first, e.g. 'r make it shorter'): ")
    else:
        numbers = ", ".join(f"#{i}" for i in ids)
        question = (f"\nApprove which? y = all, n = none, or type the numbers to write "
                    f"only some (shown as {numbers}; e.g. {ids[0]},{ids[1]}).\n"
                    f"To change a draft first: r <number> <what to change>, "
                    f"e.g. 'r {ids[-1]} make it shorter': ")
    while True:
        answer = input_fn(question).strip()
        lower = answer.lower()
        if lower == "y":
            return set(ids), answer
        if lower == "n":
            return set(), answer
        # "r all <change>", "r 50 <change>", "r 50, 51 <change>"
        refine = re.fullmatch(r"r\s+(all|#?\d+(?:\s*,\s*#?\d+)*)\s+(.+)", answer, re.IGNORECASE)
        if refine:
            which = refine.group(1).lower()
            targets = ids if which == "all" else [int(n) for n in re.findall(r"\d+", which)]
            if all(t in ids for t in targets):
                return None, (targets, refine.group(2))
        refine_one = re.fullmatch(r"r\s+(\D.*)", answer, re.IGNORECASE)
        if refine_one and len(ids) == 1:
            return None, (ids, refine_one.group(1))
        parts = lower.replace("#", "").replace(" ", "").split(",")
        if parts and all(part.isdigit() and int(part) in ids for part in parts):
            return {int(part) for part in parts}, answer
        print(f"   Please type y, n, numbers from this list: {', '.join(map(str, ids))}, "
              f"or r <number> <what to change>")


def print_refined(item):
    """Terminal view of one refined draft: old vs new, then its issues."""
    print(f"\n   {item['message']}")
    if item["before"]:
        print(f"     draft before:  {indent(item['before'], 20)}")
        print(f"     draft now:     {indent(item['now'], 20)}")
    for found in item["issues"]:
        print(f"     [{found['severity']}] {found['text']}")


def review(store, run_id, record, llm, input_fn=input):
    """Terminal approval: show this run's proposed operations, ask the user,
    then let decide() write what they approve.
    Returns one line per operation saying what happened (empty if none)."""
    ops = pending_ops(store, run_id)
    if not ops:
        return []
    print("\nProposed changes (nothing is written yet):")
    snapshot = Snapshot()  # each document read once for the whole preview
    for op in ops:
        print(describe(op, snapshot))
    record("preview", {"operations": [op["id"] for op in ops]})

    while True:
        chosen, answer = ask_approval(ops, input_fn)
        if chosen is not None:
            break
        targets, instruction = answer  # refine drafts, show old vs new, then ask again
        refine_ops(store, run_id, targets, instruction, record, llm, show=print_refined)
        ops = pending_ops(store, run_id)

    # Ask the extra questions first, then decide() checks everything and writes
    choices = {}
    for op in ops:
        question = needs_choice(op) if op["id"] in chosen else None
        if question == "scope":
            choices[op["id"]] = ask_scope(op, input_fn)
        elif question == "conflict":
            choices[op["id"]] = ask_choice(op, input_fn)
    results = decide(store, run_id, chosen, choices, record, answer)
    for line in results:
        print(f"   {line}")
    return results


def format_events(events):
    """The activity log of one run, one line per event."""
    lines = []
    for event in events:
        data = event["data"]
        time = event["at"][11:]
        kind = event["kind"]
        if kind == "llm_call":
            tokens = data.get("tokens") or {}
            chosen = ", ".join(data["tools_chosen"]) or "answer"
            detail = (f"{data['model']}, {data['seconds']}s, "
                      f"{tokens.get('input', '?')} in / {tokens.get('output', '?')} out -> {chosen}")
        elif kind == "tool_call":
            detail = f"{data['name']}({data['arguments']})"
        elif kind == "tool_result":
            detail = data["result"][:120]
        elif kind in ("user_message", "answer"):
            detail = data["text"][:120].replace("\n", " ")
        else:
            detail = str(data)[:160]
        lines.append(f"{time}  {kind:<12} {detail}")
    return "\n".join(lines)
