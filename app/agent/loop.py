"""The agent loop, in the terminal: the LLM picks tools, our code runs them.

Run with: python -m app.agent.loop
"""

import json
import re
import time
from datetime import date

from app import config
from app.agent.approval.operations import pending_ops
from app.agent.approval.terminal import format_events, review
from app.agent.approval.undo import mark_checked, undo
from app.errors import explain, raw
from app.llm.gateway import Gateway
from app.store.db import UNDOABLE_STATUSES, Store
from app.tools.proposals import set_context
from app.tools.registry import run_tool, tool_schemas

MAX_ROUNDS = 8  # tool rounds per message, so the loop can never run forever

SYSTEM_PROMPT = """You are a document assistant for an intern's two work records:
a company work log (Google Sheet) and a university logbook (.docx).

Today is {today}. Dates are written dd/mm (day first). If the year is not given,
use the most recent date that is not in the future. Pass dates to tools as dd/mm/yyyy.

What you can do now: read both records, search them, run the audit, and PROPOSE
changes. After your answer, the app shows the proposals to the user, who approves
or rejects them; the app does the writing and reports it, not you. The user may
use the terminal or the web page, so do not describe buttons or commands for
approving, refining or undoing: just say the changes are in the preview for
review. If asked for something you cannot do, say no, not yet, and say what you
can do instead.

Rules:
- Answer only from tool results. If the records do not say, say so; never guess.
- Never invent a value the user did not give: no times, Mode, challenges,
  learnings, next steps, clients or causes from your own guess or from other
  days. Leave it out and ask the user for it.
- For a format change (font, size, date alignment, leave wording), call
  change_setting; the app asks the user whether to also reformat existing entries.
  Columns and tables cannot be changed by chat.
- To log work, call log_update with the user's notes exactly as written. Do not
  draft the entries yourself.
- If the user asks how something would be written, show the text; do not call
  write tools. Call write tools only when the user asks to log or write.
- Write tools only propose changes. Never say that something was saved or written.
- If a tool proposes nothing (0 changes), say so plainly and give the reasons from
  the result. Do not say that proposals are shown.
- Undo is done by the app, not by you: "undo" (the last approved changes) or
  "undo 3" / "undo 3,5" in the chat, or the Undo buttons in the web page's
  Activity tab. If asked to undo, tell them this.
- Read only what the question needs. Do not search other dates for examples.
- Records change between messages (the user approves writes and undoes them).
  When asked what a record holds now, read it again; do not answer from earlier results.
- If a request needs something your tools cannot do, say so and why.
- Keep answers short and plain.
"""


def short(text, limit=200):
    return text if len(text) <= limit else text[:limit] + "..."


def call_llm(llm, messages, tools, record):
    """One LLM call, timed and recorded in the activity log."""
    started = time.perf_counter()
    reply = llm.chat_tools(messages, tools, step="agent")
    record("llm_call", {
        "model": config.LLM_MODEL,  # from our config, not the model's own claim
        "seconds": round(time.perf_counter() - started, 2),
        "tokens": reply["tokens"],
        "tools_chosen": [c["name"] for c in reply["tool_calls"]],
        "text": short(reply["content"] or ""),
    })
    messages.append(reply["message"])
    return reply


def drop(line):
    """A show() that shows nothing: the web page reads the same steps from the events."""


def ask(llm, messages, tools, record, show=drop):
    """Run one user message through the loop; returns the final answer.

    record(kind, data) saves an event to the activity log; show(line) displays a
    progress line (the terminal passes print). The loop itself never prints.
    """
    for _ in range(MAX_ROUNDS):
        reply = call_llm(llm, messages, tools, record)
        if not reply["tool_calls"]:
            return reply["content"] or "(no answer)"
        for call in reply["tool_calls"]:
            show(f"  [tool] {call['name']}({json.dumps(call['arguments'], ensure_ascii=False)})")
            record("tool_call", {"name": call["name"], "arguments": call["arguments"]})
            result = run_tool(call["name"], call["arguments"])
            show(f"  [result] {short(result)}")
            record("tool_result", {"name": call["name"], "result": short(result, 500)})
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})

    # Out of rounds: one last call with no tools, so it must answer with what it has
    show(f"  [limit] {MAX_ROUNDS} tool rounds used; asking for an answer without tools")
    record("limit", {"rounds": MAX_ROUNDS})
    messages.append({"role": "user", "content": "Tool limit reached. Answer now using only "
                     "the results above, and say what you could not check."})
    reply = call_llm(llm, messages, None, record)
    return reply["content"] or "(no answer)"


def undo_targets(text, store):
    """Which operations an undo command means, or None if it is not an undo command.

    "undo" / "undo all" / "undo last": every written change of the last run that wrote.
    "undo 6" / "undo 6,14" / "undo #6 #14": those operations.
    """
    text = text.strip().lower()
    if re.fullmatch(r"undo(\s+(for\s+)?(all|last|everything))?", text):
        run = store.last_written_run()
        return [op["id"] for op in store.operations(run)
                if op["status"] in UNDOABLE_STATUSES
                and op["kind"] in ("sheet_row", "logbook_entry", "record")] if run else []
    if re.fullmatch(r"undo\s+#?\d+([\s,]+#?\d+)*", text):
        return [int(n) for n in re.findall(r"\d+", text)]
    return None


def checked_targets(text):
    """The operations a "checked #6" / "checked 6,7" command means, or None."""
    text = text.strip().lower()
    if re.fullmatch(r"checked\s+#?\d+([\s,]+#?\d+)*", text):
        return [int(n) for n in re.findall(r"\d+", text)]
    return None


def tell_agent(messages, lines):
    """Let the LLM know what the app wrote or undid, so it does not rely on old reads."""
    if lines:
        messages.append({"role": "user", "content": "[Note from the app, not the user] "
                         + " ".join(lines) + " The records changed; read them again before "
                         "answering about their current content."})


class Session:
    """What one chat keeps between messages: the model, the store, the tools and
    the conversation so far. The terminal and the web page each hold one."""

    def __init__(self, show=drop):
        self.show = show  # where progress lines go: print in the terminal, nowhere on the page
        self.llm = Gateway.from_config()
        self.store = Store()
        self.tools = tool_schemas()
        self.messages = [{"role": "system",
                          "content": SYSTEM_PROMPT.format(today=f"{date.today():%A %d/%m/%Y}")}]

    def recorder(self, run_id):
        """A record(kind, data) function that saves events to this run's activity log."""
        return lambda kind, data: self.store.log(run_id, kind, data)


def handle_message(session, text):
    """Handle one message from the user. Nothing is written here: write tools only
    save proposals in the store, and approval happens afterwards (review / decide).

    Returns {"run_id", "kind", "text"}; kind is "log", "checked", "undo", "answer" or "error".
    """
    text = text.strip()
    if not text:
        raise ValueError("empty message")
    store = session.store

    # Commands handled by code, without the LLM
    # Only exactly "log" or "log <number>"; "log meeting notes" is an order for the agent
    words = text.lower().split()
    if words[0] == "log" and (len(words) == 1 or (len(words) == 2 and words[1].isdigit())):
        run = int(words[1]) if len(words) == 2 else store.last_run_id()
        return {"run_id": run, "kind": "log",
                "text": f"Activity log of run {run}:\n{format_events(store.events(run))}"}

    run_id = store.start_run(text, config.LLM_PROVIDER, config.LLM_MODEL)
    record = session.recorder(run_id)
    to_check = checked_targets(text)
    if to_check is not None:  # code only: no model, no document, no record
        results = [mark_checked(store, op_id, record) for op_id in to_check]
        return {"run_id": run_id, "kind": "checked", "text": "\n".join(results)}
    to_undo = undo_targets(text, store)
    if to_undo is not None:
        if not to_undo:
            results = ["There are no written changes to undo."]
        else:
            # Newest first, so changes to the same cell unwind in the right order;
            # one logbook backup for the whole command
            backups = {}
            results = [undo(store, op_id, record, backups)
                       for op_id in sorted(to_undo, reverse=True)]
        tell_agent(session.messages, results)
        return {"run_id": run_id, "kind": "undo", "text": "\n".join(results)}

    llm = session.llm.for_run(store, run_id)  # every model call of this run is logged to it
    set_context(store, run_id, llm)  # write tools save their proposals to this run
    record("user_message", {"text": text})
    session.messages.append({"role": "user", "content": text})
    try:
        answer = ask(llm, session.messages, session.tools, record,
                     show=getattr(session, "show", drop))  # test sessions may have none
    except Exception as error:  # report plainly, keep the chat going
        # The plain wording is kept too, so Activity can show why the run failed
        record("error", {"error": raw(error), "message": explain(error)})
        return {"run_id": run_id, "kind": "error", "text": explain(error)}
    record("answer", {"text": answer})
    return {"run_id": run_id, "kind": "answer", "text": answer}


def main():
    session = Session(show=print)
    stuck = session.store.mark_interrupted()  # once per start; documents untouched
    if stuck:
        print("Interrupted while writing (check these in the documents, then say "
              "'checked #n'): " + ", ".join(f"#{n}" for n in stuck))
    files = ("REAL FILES: writes change your real Sheet and logbook"
             if config.FILES_MODE == "real" else "TESTING copies")
    print(f"Agent ready ({config.LLM_PROVIDER} / {config.LLM_MODEL}) · {files}")
    print("Commands: 'log' (last run's activity), 'log 5', 'undo' (last approved changes), "
          "'undo 3' or 'undo 3,5', 'exit'.")
    while True:
        text = input("\nyou> ").strip()
        if text.lower() in ("exit", "quit"):
            break
        if not text:
            continue
        reply = handle_message(session, text)
        prefix = "agent> " if reply["kind"] in ("answer", "error") else ""
        print(f"\n{prefix}{reply['text']}")
        if reply["kind"] == "error" and not pending_ops(session.store, reply["run_id"]):
            continue  # changes saved before an error are still reviewed (P1e)
        if reply["kind"] not in ("answer", "error"):
            continue
        record = session.recorder(reply["run_id"])
        try:  # the user approves; the code writes
            tell_agent(session.messages, review(session.store, reply["run_id"], record,
                                                     session.llm.for_run(session.store, reply["run_id"])))
        except Exception as error:  # report plainly, keep the chat going
            record("error", {"error": raw(error)})
            print(f"\nagent> {explain(error)}")


if __name__ == "__main__":
    main()
