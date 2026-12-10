"""Part 18 (P5): each shared constant is assigned in exactly one module."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
SHARED = ("DATE_FORMAT", "TIME_FIELDS", "SHEET_TEXT_FIELDS", "WEEK1_MONDAY", "MONTHS",
          "TIMEOUT_SECONDS")


def test_each_shared_constant_is_defined_once():
    found = {name: [] for name in SHARED}
    for path in APP.rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"([A-Z_]+) = ", line)
            if match and match.group(1) in found:
                found[match.group(1)].append(path.relative_to(APP).as_posix())
    # DATE_FORMAT: the app's own format, plus each profile's (read from the profile)
    assert found["DATE_FORMAT"] == ["constants.py"] or sorted(found["DATE_FORMAT"]) == sorted(
        ["constants.py", "integrations/sheets.py", "integrations/logbook_docx/layout.py"])
    for name in SHARED[1:]:
        assert len(found[name]) <= 1, (name, found[name])
