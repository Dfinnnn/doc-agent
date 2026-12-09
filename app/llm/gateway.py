"""The one door to the model (Part 23): every model call goes through a Gateway.

A Gateway wraps an adapter (base.LLM) and writes one small row per call to the call
log: model, kind, step, tokens, time, outcome. No prompt or reply text, no key.
Logging never breaks the work: if the log cannot be written, the answer still
returns and a warning is printed once. A model error is logged, then raised unchanged.
"""

import sys
import time

from app import config
from app.errors import explain
from app.llm.openai_compat import OpenAICompatLLM
from app.store.db import now
from app.store.records import DEFAULT_WORKSPACE

# Which part of the app asked; fixed strings in code, never chosen by the model
STEPS = ("agent", "draft_log_update", "draft_entry", "draft_sync", "refine",
         "summarize", "soft_check", "connection_check", "draft_report")

ERROR_TEXT_LIMIT = 300


class Gateway:
    def __init__(self, adapter, model, store=None, run_id=None, workspace=DEFAULT_WORKSPACE):
        """store=None: nothing is logged (the command-line checks)."""
        self.adapter = adapter
        self.model = model
        self.store = store
        self.run_id = run_id
        self.workspace = workspace
        self.log_failed = False  # warn once per gateway, not on every call

    @classmethod
    def from_config(cls, store=None, run_id=None):
        """The only place a model client is made."""
        return cls(OpenAICompatLLM.from_config(), config.LLM_MODEL, store, run_id)

    def for_run(self, store, run_id):
        """A gateway for one run, sharing this one's model client."""
        return Gateway(self.adapter, self.model, store, run_id, self.workspace)

    def chat_json(self, system, user, step):
        data, tokens = self._call("json", step, lambda: self.adapter.chat_json(system, user))
        return data

    def chat_tools(self, messages, tools, step):
        reply = self._call("tools", step, lambda: self.adapter.chat_tools(messages, tools))
        return reply

    def _call(self, kind, step, send):
        if step not in STEPS:
            raise ValueError(f"unknown model call step '{step}'")
        started = time.perf_counter()
        try:
            result = send()
        except Exception as error:
            self._log(kind, step, None, started, "error", explain(error))
            raise  # unchanged, so the error messages stay the same
        tokens = result[1] if kind == "json" else result.get("tokens")
        self._log(kind, step, tokens, started, "ok", None)
        return result

    def _log(self, kind, step, tokens, started, outcome, error):
        if self.store is None:
            return
        ms = round((time.perf_counter() - started) * 1000)
        try:
            self.store.add_llm_call(
                run_id=self.run_id, workspace=self.workspace, at=now(), model=self.model,
                kind=kind, step=step,
                tokens_in=tokens.get("input") if tokens else None,
                tokens_out=tokens.get("output") if tokens else None,
                ms=ms, outcome=outcome, error=error[:ERROR_TEXT_LIMIT] if error else None)
        except Exception as log_error:  # never let the log break the answer
            if not self.log_failed:
                self.log_failed = True
                print(f"Warning: the model call log could not be written "
                      f"({explain(log_error)}); calls are not logged for now.", file=sys.stderr)
