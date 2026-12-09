"""The API's front door (Part 15): every request passes here before any endpoint.

It refuses, with a plain sentence:
- a Host header that is not this app's own address (400). A web page on another
  site can point its own domain name at 127.0.0.1 ("DNS rebinding"); its requests
  then carry that domain as the Host, so they are refused here;
- a state-changing request (POST, PUT, PATCH, DELETE) sent by another site: a
  foreign or "null" Origin, or Sec-Fetch-Site "cross-site" (403), or a body that
  is not JSON (415), which is what a plain HTML form on another site would send.

The allowed addresses come from app/config.py.
"""

import json

from app import config

CHANGES_STATE = {"POST", "PUT", "PATCH", "DELETE"}


def plain_response(status, text):
    """A finished response as the two ASGI messages: {"detail": text} as JSON."""
    body = json.dumps({"detail": text}).encode()
    return [{"type": "http.response.start", "status": status,
             "headers": [(b"content-type", b"application/json"),
                         (b"content-length", str(len(body)).encode())]},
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
        if refused:
            for message in plain_response(*refused):
                await send(message)
            return
        await self.app(scope, receive, send)
