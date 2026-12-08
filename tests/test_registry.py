"""Every tool is marked "read" or "propose", and the mark is never sent to the model.
For now the mark is information only; enforcing it (rule R13) comes in a later part."""

import json

from app.tools.registry import TOOLS, tool_schemas


def test_every_tool_is_marked_read_or_propose():
    assert {name: tool["access"] for name, tool in TOOLS.items()
            if tool.get("access") not in ("read", "propose")} == {}


def test_the_mark_is_not_part_of_what_the_model_sees():
    assert "access" not in json.dumps(tool_schemas())
    assert len(tool_schemas()) == len(TOOLS)  # every tool is still offered
