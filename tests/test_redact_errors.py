"""Part 18 (S8): no Sheet ID and no folder path in a stored error, an event, the
call log or what the page is sent. A fake ID only; nothing reaches a Sheet."""

import json

from app import config, errors
from app.agent.approval import decision
from app.agent.approval.decision import decide
from app.api import main
from app.store.db import Store
from tests.asgi import request

FAKE_ID = "1FakeSheetIdAbcdefghijklmnopqrstuvwxyz0123"
OTHER_ID = "1OtherSheetNotInEnvAbcdefghijklmnop456"
PATH = r"C:\Users\someone\Secret Folder\agent.db"


def test_redact_hides_known_ids_link_ids_and_paths_but_keeps_dates(monkeypatch):
    monkeypatch.setattr(config, "KNOWN_SHEET_IDS", (FAKE_ID,))
    text = errors.redact(f"sheet {FAKE_ID} and https://docs.google.com/spreadsheets/d/"
                         f"{OTHER_ID}/edit failed on 10/11/2026 at {PATH}")
    assert FAKE_ID not in text and OTHER_ID not in text and "someone" not in text
    assert "10/11/2026" in text and "agent.db" in text


def test_a_failed_write_stores_and_shows_no_sheet_id_or_path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "KNOWN_SHEET_IDS", (FAKE_ID,))
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)

    def execute(op, choice):
        raise OSError(f"HttpError 500 for spreadsheet {FAKE_ID}, cache {PATH}")
    monkeypatch.setattr(decision, "execute", execute)

    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("test", "fake", "fake")
    op_id = store.add_operation(run_id, "sheet_row", "10/11/2026", {"date": "10/11/2026"}, [])
    store.add_llm_call(run_id=run_id, workspace="w", at="now", model="m", kind="k", step="s",
                       tokens_in=0, tokens_out=0, ms=0, outcome="error",
                       error=f"bad sheet {FAKE_ID}")
    decide(store, run_id, [op_id], {}, lambda kind, data: store.log(run_id, kind, data))

    monkeypatch.setitem(main.read_state, "store", store)
    status, _, body = request(main.app, "GET", f"/api/runs/{run_id}/events")
    assert status == 200
    shown = body.decode()
    stored = json.dumps([store.operation(op_id), store.events(run_id), store.llm_calls(run_id)])
    for text in (shown, stored):
        assert FAKE_ID not in text and "someone" not in text and "Secret Folder" not in text
    assert "(the Sheet)" in shown  # the error is still there, only the ID is gone
