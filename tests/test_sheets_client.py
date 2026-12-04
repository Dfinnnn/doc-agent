"""The Sheets client is built and signed in once per key file, then reused, and every
request still gets its own connection. Google is faked here: the key file, the
sign-in and the network are stand-ins, so nothing leaves this computer."""

import httplib2
import pytest
from google.auth.exceptions import RefreshError

from app.integrations import sheets

OK = httplib2.Response({"status": "200"})


class FakeCreds:
    """A signed-in service account. refuse=1 makes Google refuse the first sign-in."""

    def __init__(self, key_file, refuse=0):
        self.key_file = key_file
        self.refuse = refuse
        self.sign_ins = 0

    def before_request(self, request, method, url, headers):
        self.sign_ins += 1
        if self.refuse:
            self.refuse -= 1
            raise RefreshError("invalid_grant: refused")
        headers["authorization"] = "Bearer fake-token"


class FakeHttp:
    """A connection; every one made is kept in FakeHttp.made, with the requests it sent."""
    made = []

    def __init__(self, timeout=None):
        self.requests = 0
        FakeHttp.made.append(self)

    def request(self, uri, method="GET", body=None, headers=None, **kwargs):
        self.requests += 1
        return OK, b'{"values": [["Date"]]}'


@pytest.fixture
def google(monkeypatch):
    """Fakes the key file, the sign-in and the network. Returns the list of key files
    loaded, each with its FakeCreds."""
    sheets.client_for.cache_clear()
    FakeHttp.made = []
    loaded = []
    settings = {"refuse": 0, "unreadable": 0}  # how many sign-ins / key reads fail first

    def load_key(key_file, scopes):
        creds = FakeCreds(key_file, refuse=settings["refuse"])
        loaded.append(creds)
        if settings["unreadable"]:
            settings["unreadable"] -= 1
            raise FileNotFoundError(2, "No such file", str(key_file))
        return creds

    monkeypatch.setattr(sheets.service_account.Credentials, "from_service_account_file", load_key)
    monkeypatch.setattr(sheets.httplib2, "Http", FakeHttp)
    monkeypatch.setattr(sheets.config, "SERVICE_ACCOUNT_FILE", "tests/key-a.json")
    yield {"loaded": loaded, "settings": settings}
    sheets.client_for.cache_clear()  # no fake client is left for other tests


def test_many_calls_sign_in_once(google):
    for _ in range(3):
        assert sheets.read_range("October2026", "A1:K1") == [["Date"]]
    assert [c.key_file for c in google["loaded"]] == ["tests/key-a.json"]  # one sign-in
    assert google["loaded"][0].sign_ins == 3  # its token is reused by every request


def test_every_request_gets_its_own_connection(google):
    for _ in range(3):
        sheets.read_range("October2026", "A1:K1")
    used = [http for http in FakeHttp.made if http.requests]
    assert len(used) == 3 and all(http.requests == 1 for http in used)
    assert FakeHttp.made[0].requests == 0  # the client's shared connection is never used


def test_two_key_files_give_two_clients(google, monkeypatch):
    first = sheets.get_service()
    monkeypatch.setattr(sheets.config, "SERVICE_ACCOUNT_FILE", "tests/key-b.json")
    second = sheets.get_service()
    monkeypatch.setattr(sheets.config, "SERVICE_ACCOUNT_FILE", "tests/key-a.json")
    assert first is not second
    assert sheets.get_service() is first
    assert [c.key_file for c in google["loaded"]] == ["tests/key-a.json", "tests/key-b.json"]


def test_a_key_file_that_cannot_be_read_is_not_stored(google):
    google["settings"]["unreadable"] = 1
    with pytest.raises(FileNotFoundError):
        sheets.get_service()
    assert sheets.read_range("October2026", "A1:K1") == [["Date"]]  # tried again
    assert len(google["loaded"]) == 2


def test_a_refused_sign_in_is_not_stored_as_if_it_worked(google):
    google["settings"]["refuse"] = 1
    with pytest.raises(RefreshError):
        sheets.read_range("October2026", "A1:K1")
    assert sheets.read_range("October2026", "A1:K1") == [["Date"]]
    creds = google["loaded"][0]
    assert len(google["loaded"]) == 1 and creds.sign_ins == 2  # same client, signs in again
