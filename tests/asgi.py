"""A tiny test client: calls the web app directly, with no network and no extra library.

FastAPI is an ASGI app: a function called with (scope, receive, send). This helper
builds the request "scope", hands the body over in pieces through receive(), and
collects what the app sends back. It runs the whole real app, middleware included.

    status, headers, body = request(app, "POST", "/api/chat", json={"text": "hi"})
"""

import asyncio
import json as jsonlib


def request(app, method, path, *, json=None, body=None, headers=None,
            host="127.0.0.1:8000", chunks=1, content_length=True):
    """Send one request to `app` and return (status, headers, body).

    headers: extra request headers {name: value}; "host" sets the Host header.
    json:    a value sent as JSON with Content-Type application/json.
    body:    raw bytes instead (no Content-Type is added).
    chunks:  how many pieces the body is sent in (like a chunked upload).
    content_length: False leaves Content-Length out, as a chunked upload does.
    The returned headers are a dict with lower-case names; body is bytes.
    If the app raises after it has answered (as it does for a 500, so the server
    log keeps the full error), the answer is still returned.
    """
    sent = {"content-type": "application/json"} if json is not None else {}
    if json is not None:
        body = jsonlib.dumps(json).encode()
    body = body or b""
    sent["host"] = host
    if body and content_length:
        sent["content-length"] = str(len(body))
    sent.update({k.lower(): v for k, v in (headers or {}).items()})

    path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
             "query_string": query.encode(), "root_path": "",
             "headers": [(k.encode(), v.encode()) for k, v in sent.items()],
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8000)}

    size = max(1, -(-len(body) // chunks)) if body else 1
    pieces = [body[i:i + size] for i in range(0, len(body), size)] or [b""]
    messages = [{"type": "http.request", "body": piece, "more_body": i < len(pieces) - 1}
                for i, piece in enumerate(pieces)]
    reply = {"status": None, "headers": {}, "body": b""}

    async def receive():
        if messages:
            return messages.pop(0)
        await asyncio.Event().wait()  # like a real browser: stays connected until the end

    async def send(message):
        if message["type"] == "http.response.start":
            reply["status"] = message["status"]
            reply["headers"] = {k.decode().lower(): v.decode() for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            reply["body"] += message.get("body", b"")

    try:
        asyncio.run(app(scope, receive, send))
    except Exception:
        if reply["status"] is None:
            raise
    return reply["status"], reply["headers"], reply["body"]
