import os

import psycopg
from fastapi.testclient import TestClient

from apps.api.main import app
from apps.provider import provider


def test_health():
    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/live", "/ready"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["x-request-id"]
    error = client.get("/missing")
    assert error.json() == {
        "error": "http_404",
        "request_id": error.headers["x-request-id"],
    }


def test_refund():
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        (data,) = db.execute("select payload from demo where name='refund'").fetchone()
    spans = data["spans"]
    a, b = spans
    assert max(a["start"], b["start"]) < min(a["end"], b["end"])
    assert sum(s["status"] == "timeout" for s in spans) == 1
    assert data["expected"] == {
        "wall_ms": max(s["end"] for s in spans),
        "calls": 2,
        "timeouts": 1,
        "unsupported": 1,
        "usd": "0.0125",
    }
    assert TestClient(provider).post("/refund").json() == data["claims"]
    assert len(data["claims"]) == 1 and data["claims"][0]["supported"] is False
