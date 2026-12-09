"""Part 15: the API refuses foreign hosts and requests from other websites."""

import pytest

from app.api.main import app
from tests.asgi import request

# A POST to an address with no endpoint: if the guard lets it through, the app
# answers 405, and no session, database or document is touched.
POST = "/api/no-such-endpoint"


def test_own_host_is_allowed():
    assert request(app, "GET", "/api/health")[0] == 200
    assert request(app, "GET", "/api/health", host="localhost:8000")[0] == 200


@pytest.mark.parametrize("host", ["evil.example:8000", "127.0.0.1:9000", "localhost",
                                  "0.0.0.0:8000", "127.0.0.1.evil.example:8000"])
def test_foreign_host_gets_400(host):
    status, _, body = request(app, "GET", "/api/health", host=host)
    assert status == 400
    assert b"not allowed" in body


def test_foreign_host_cannot_post_either():
    assert request(app, "POST", POST, json={}, host="evil.example:8000")[0] == 400


@pytest.mark.parametrize("origin", ["http://evil.example", "null",
                                    "http://127.0.0.1:9000", "https://127.0.0.1:8000"])
def test_foreign_origin_gets_403(origin):
    status, _, body = request(app, "POST", POST, json={}, headers={"Origin": origin})
    assert status == 403
    assert b"other websites" in body


def test_cross_site_fetch_gets_403():
    status, _, _ = request(app, "POST", POST, json={}, headers={"Sec-Fetch-Site": "cross-site"})
    assert status == 403


def test_form_post_gets_415():
    status, _, body = request(app, "POST", POST, body=b"approved=1",
                              headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert status == 415
    assert b"JSON" in body


def test_post_without_content_type_gets_415():
    assert request(app, "POST", POST, body=b"{}")[0] == 415


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://127.0.0.1:8000"},
                                     {"Origin": "http://localhost:8000", "Sec-Fetch-Site": "same-origin"},
                                     {"Content-Type": "application/json; charset=utf-8"}])
def test_own_page_post_passes_the_guard(headers):
    # The guard lets it through; the app then answers 405 (no such endpoint).
    status, _, _ = request(app, "POST", POST, json={}, headers=headers)
    assert status == 405


def test_reads_from_another_origin_are_not_blocked_by_origin():
    # GET changes nothing; the browser itself keeps other sites from reading the answer.
    assert request(app, "GET", "/api/health", headers={"Origin": "http://evil.example"})[0] == 200
