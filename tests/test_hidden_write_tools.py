"""Part 18 (S6): the model cannot reach the low-level text tools, so a row it drafted
itself (with an invented fact) can never skip log_update's fact check into the preview."""

import json

from app.tools import registry


def test_the_text_carrying_write_tools_are_not_offered_to_the_model():
    names = {schema["function"]["name"] for schema in registry.tool_schemas()}
    assert "write_sheet_rows" not in names and "write_logbook_entries" not in names
    assert "log_update" in names  # the checked way in stays


def test_a_self_drafted_row_with_an_invented_fact_reaches_no_preview(monkeypatch):
    saved = []
    from app.tools import proposals
    monkeypatch.setattr(proposals, "save_proposal", lambda *args, **kw: saved.append(args))
    row = {"date": "10/11/2026", "mode": "WFO", "clock_in": "09:00", "clock_out": "18:00",
           "break_time": "01:00", "tasks": "Met client Zorro Corp for 5 hours"}
    result = json.loads(registry.run_tool("write_sheet_rows", {"rows": [row]}))
    assert "Unknown tool" in result["error"]
    result = json.loads(registry.run_tool("write_logbook_entries",
                                          {"entries": [{"date": "10/11/2026", "activities": ["x"]}]}))
    assert "Unknown tool" in result["error"]
    assert saved == []
