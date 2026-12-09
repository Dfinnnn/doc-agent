"""Part 15: security headers on every response; the page still loads under them;
errors stay plain."""

import re

import pytest

from app import config
from app.api.guard import CONTENT_SECURITY_POLICY
from app.api.main import app
from tests.asgi import request

EXPECTED = {"content-security-policy": CONTENT_SECURITY_POLICY,
            "x-content-type-options": "nosniff",
            "referrer-policy": "no-referrer"}
J = {"Content-Type": "application/json"}


def has_security_headers(headers):
    return all(headers.get(name) == value for name, value in EXPECTED.items())


def test_policy_is_exactly_the_agreed_one():
    assert CONTENT_SECURITY_POLICY == (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'")
    assert "unsafe" not in CONTENT_SECURITY_POLICY


@pytest.mark.parametrize("path,kind", [("/", "text/html"), ("/app.js", "javascript"),
                                       ("/style.css", "text/css")])
def test_page_and_its_files_load_with_the_headers(path, kind):
    status, headers, body = request(app, "GET", path)
    assert status == 200 and body
    assert kind in headers["content-type"]
    assert has_security_headers(headers)


def test_page_has_no_inline_code_the_policy_would_block():
    page = (config.PROJECT_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    script = (config.PROJECT_ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", page) == []   # inline scripts
    assert "<style" not in page and "style=" not in page               # inline styles
    assert re.findall(r"\son[a-z]+=", page) == []                       # onclick=… handlers
    assert "style=" not in script and "javascript:" not in script       # in built HTML
    assert "eval(" not in script and "new Function" not in script
    # Every file the page loads is from this site (relative paths only)
    for ref in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert "//" not in ref, ref


def test_api_answer_has_the_headers():
    assert has_security_headers(request(app, "GET", "/api/health")[1])


@pytest.mark.parametrize("args,status", [
    (dict(method="GET", path="/api/health", host="evil.example:8000"), 400),
    (dict(method="POST", path="/api/x", json={}, headers={"Origin": "null"}), 403),
    (dict(method="POST", path="/api/x", body=b"a=1"), 415),
    (dict(method="POST", path="/api/x", body=b"x" * (config.MAX_BODY_BYTES + 1), headers=J), 413),
    (dict(method="GET", path="/api/runs?limit=0"), 422),
])
def test_refusals_have_the_headers(args, status):
    got, headers, body = request(app, args.pop("method"), args.pop("path"), **args)
    assert got == status
    assert has_security_headers(headers)
    assert b'"detail"' in body


def test_unexpected_error_is_plain_with_headers_and_no_path(monkeypatch):
    import app.api.main as main

    def broken():
        raise OSError(r"cannot open C:\Users\someone\secret folder\agent.db")
    monkeypatch.setattr(main, "reading", broken)
    status, headers, body = request(app, "GET", "/api/progress")
    assert status == 500
    assert has_security_headers(headers)
    assert b"Traceback" not in body and b"Users" not in body and b"secret folder" not in body
    assert b"agent.db" in body
