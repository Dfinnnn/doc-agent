"""The API's front door (Part 15): every request passes here before any endpoint.

It refuses, with a plain sentence:
- a Host header that is not this app's own address (400). A web page on another
  site can point its own domain name at 127.0.0.1 ("DNS rebinding"); its requests
  then carry that domain as the Host, so they are refused here;
- a state-changing request (POST, PUT, PATCH, DELETE) sent by another site: a
  foreign or "null" Origin, or Sec-Fetch-Site "cross-site" (403), or a body that
  is not JSON (415), which is what a plain HTML form on another site would send;
- a body larger than config.MAX_BODY_BYTES (413), before anything parses it:
  first by its Content-Length, then by counting while the guard reads it, so a
  body sent in pieces without a length (or with a false one) cannot get past it.
  The guard reads the whole body (at most the limit) and hands it on in one piece.

Every response it lets out, and every refusal, carries SECURITY_HEADERS: the page
may only load this site's own scripts, styles and data (no inline code), may not
be shown inside another site's frame, and sends no Referer.

The allowed addresses come from app/config.py.
"""

import json

from app import config

CHANGES_STATE = {"POST", "PUT", "PATCH", "DELETE"}
TOO_LARGE = (413, "The request is too large.")
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'")
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
RAW_SECURITY_HEADERS = [(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()]


def plain_response(status, text):
    """A finished response as the two ASGI messages: {"detail": text} as JSON."""
    body = json.dumps({"detail": text}).encode()
    return [{"type": "http.response.start", "status": status,
             "headers": [(b"content-type", b"application/json"),
                         (b"content-length", str(len(body)).encode()),
                         *RAW_SECURITY_HEADERS]},
            {"type": "http.response.body", "body": body}]


def refusal(method, headers):
    """Why this request is refused as (status, text), or None if it may go on.
    headers: {lower-case name: value}."""
    if headers.get("host") not in config.ALLOWED_HOSTS:
        return 400, "This address is not allowed. Open the app at http://127.0.0.1:8000/."
    if method not in CHANGES_STATE:
        return None
    origin = headers.get("origin")
    if origin is not None and origin not in config.ALLOWED_ORIGINS:
        return 403, "Requests from other websites are not allowed."
    if headers.get("sec-fetch-site") == "cross-site":
        return 403, "Requests from other websites are not allowed."
    content_type = headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return 415, "Send the request as JSON (Content-Type: application/json)."
    return None


def too_large_by_length(headers):
    """True when Content-Length is given and over the limit (or not a number)."""
    length = headers.get("content-length")
    if length is None:
        return False
    return not length.isdigit() or int(length) > config.MAX_BODY_BYTES


async def read_body(receive):
    """The whole request body, or None as soon as it passes the limit."""
    body = b""
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return body
        body += message.get("body", b"")
        if len(body) > config.MAX_BODY_BYTES:
            return None
        if not message.get("more_body", False):
            return body


def replay(body, receive):
    """A receive() that gives the app the body already read, then waits as usual."""
    pending = [{"type": "http.request", "body": body, "more_body": False}]

    async def wrapped():
        if pending:
            return pending.pop()
        return await receive()
    return wrapped


class Guard:
    """ASGI middleware: wraps the app and checks each HTTP request first."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope["headers"]}
        refused = refusal(scope["method"], headers)
        if refused is None and too_large_by_length(headers):
            refused = TOO_LARGE
        if refused:
            for message in plain_response(*refused):
                await send(message)
            return
        body = await read_body(receive)
        if body is None:
            for message in plain_response(*TOO_LARGE):
                await send(message)
            return

        async def with_headers(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = [*message.get("headers", []),
                                      *(h for h in RAW_SECURITY_HEADERS if h[0] not in names)]
            await send(message)

        await self.app(scope, replay(body, receive), with_headers)
