"""The test helper reaches the real app."""

from app.api.main import app
from tests.asgi import request


def test_helper_reaches_the_health_endpoint():
    status, headers, body = request(app, "GET", "/api/health")
    assert status == 200
    assert b'"status":"ok"' in body
