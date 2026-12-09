"""Part 23: every model call goes through app/llm/gateway.py (P2, R15).
Fakes only: no provider is called."""

import re
from pathlib import Path

import pytest

from app.llm.gateway import Gateway
from app.store.db import Store
from app.tools import proposals, summarize
from app.tools.proposals import set_context

APP = Path(__file__).resolve().parent.parent / "app"

# app/errors.py reads the provider's error types to turn them into plain messages;
# it makes no client and sends nothing
ERROR_MESSAGES = APP / "errors.py"


def files():
    return [p for p in APP.rglob("*.py") if "__pycache__" not in p.parts]


def test_no_provider_use_outside_app_llm():
    outside = [p for p in files() if p.parent != APP / "llm"]
    found = []
    for path in outside:
        text = path.read_text(encoding="utf-8")
        for pattern in (r"OpenAI\(", r"chat\.completions", r"^\s*from openai\b", r"^\s*import openai\b"):
            if re.search(pattern, text, re.MULTILINE) and not (path == ERROR_MESSAGES and "openai" in pattern):
                found.append(f"{path.relative_to(APP)}: {pattern}")
    assert found == []


def test_only_the_gateway_makes_a_model_client():
    allowed = {APP / "llm" / "gateway.py", APP / "llm" / "openai_compat.py"}
    found = [str(p.relative_to(APP)) for p in files()
             if p not in allowed and "OpenAICompatLLM" in p.read_text(encoding="utf-8")]
    assert found == []


def test_a_tool_with_no_gateway_fails_loudly(tmp_path):
    set_context(Store(tmp_path / "agent.db"), 1)  # a message with no gateway
    with pytest.raises(RuntimeError, match="No model gateway"):
        proposals.context_llm()


class CountingAdapter:
    """Replies like the model would for a sync batch or a summary."""

    def chat_json(self, system, user):
        import json
        days = json.loads(user)["days"]
        return {"entries": [{"date": d["date"], "activities": ["Did the work"]} for d in days]}, \
            {"input": 500, "output": 40}

    def chat_tools(self, messages, tools):
        return {"content": "Short summary (02/11)", "tool_calls": [],
                "tokens": {"input": 300, "output": 20}, "message": {}}


def test_a_nested_call_is_logged_to_its_run(tmp_path):
    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("summarize", "fake", "fake-model")
    set_context(store, run_id, Gateway(CountingAdapter(), "fake-model", store, run_id))
    days = [{"date": "02/11/2026", "mode": "WFO", "tasks": "Fixed login", "challenges": "",
             "learnings": "", "next_steps": ""}]
    result = summarize.summarize_days("November 2026", days, proposals.context_llm())
    assert result == "Short summary (02/11)"
    calls = store.llm_calls(run_id)
    assert [(c["step"], c["tokens_in"], c["tokens_out"]) for c in calls] == [("summarize", 300, 20)]
