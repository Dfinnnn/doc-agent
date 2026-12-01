"""Made-up settings for every test, set before any test imports the app.

pytest runs this file first. app/config.py reads its settings the moment it is
imported, and it never replaces a setting that is already set, so these values
win over your .env. That way:
- the tests run on a fresh clone or in CI, where there is no .env;
- no test can see your keys, your Sheet or your logbook. A test that forgets
  to fake the model, Google or the logbook fails at once (the addresses below
  lead nowhere) instead of touching a real document.
"""

import os

import pytest

FAKE_SETTINGS = {
    # The model: port 9 on this computer has nothing listening, so a call fails at once
    "LLM_PROVIDER": "test",
    "LLM_MODEL": "test-model",
    "LLM_API_KEY": "test-key",
    "LLM_BASE_URL": "http://127.0.0.1:9/v1",
    # Testing mode, with documents and a key file that do not exist
    "USE_REAL_FILES": "no",
    "TEST_SHEET_ID": "test-sheet-id",
    "TEST_LOGBOOK_PATH": "tests/no-such-logbook (Testing).docx",
    "TEST_GOOGLE_SERVICE_ACCOUNT_FILE": "tests/no-such-key.json",
    # Set but empty, so the values in .env are not used either
    "GOOGLE_SERVICE_ACCOUNT_FILE": "",
    "SHEET_ID": "",
    "LOGBOOK_PATH": "",
    "REAL_SHEET_ID": "",
    "REAL_LOGBOOK_PATH": "",
    "REAL_GOOGLE_SERVICE_ACCOUNT_FILE": "",
}

os.environ.update(FAKE_SETTINGS)


@pytest.fixture
def fake_settings():
    """The made-up settings above, for tests that check them."""
    return FAKE_SETTINGS
