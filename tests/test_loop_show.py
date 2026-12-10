"""Part 18 (P5): the core loop never prints; progress lines go to show()."""

from app.agent import loop


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def chat_tools(self, messages, tools, step):
        self.calls += 1
        if self.calls == 1:
            call = {"id": "c1", "name": "read_sheet", "arguments": {"date_from": "10/11/2026"}}
            return {"content": "", "tool_calls": [call], "tokens": {},
                    "message": {"role": "assistant", "content": ""}}
        return {"content": "done", "tool_calls": [], "tokens": {},
                "message": {"role": "assistant", "content": "done"}}


def test_the_loop_prints_nothing_and_sends_its_lines_to_show(monkeypatch, capsys):
    monkeypatch.setattr(loop, "run_tool", lambda name, arguments: '{"rows": []}')
    lines = []
    answer = loop.ask(FakeLLM(), [], [], lambda kind, data: None, show=lines.append)
    assert answer == "done"
    assert capsys.readouterr().out == ""
    assert [line.split("]")[0].strip() for line in lines] == ["[tool", "[result"]


def test_without_show_the_lines_are_dropped(monkeypatch, capsys):
    monkeypatch.setattr(loop, "run_tool", lambda name, arguments: '{"rows": []}')
    assert loop.ask(FakeLLM(), [], [], lambda kind, data: None) == "done"
    assert capsys.readouterr().out == ""
