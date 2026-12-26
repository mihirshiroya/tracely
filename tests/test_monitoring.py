from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from apps.api.access import scoped
from apps.worker.__main__ import process
from tests.test_access import login


def test_receipts_cost_and_time():
    c = login()
    key = c.post("/v1/projects/demo/keys").json()["key"]
    root, child = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    event = {
        "trace": root,
        "id": child,
        "parent": root,
        "kind": "llm",
        "status": "success",
        "duration_ms": 17,
        "root_start": now.isoformat(),
        "usage": {
            "model": "fixture",
            "input_tokens": 1000,
            "cached_tokens": 200,
            "output_tokens": 100,
        },
    }

    def post(e):
        return c.post(
            "/v1/ingest/batches",
            headers={"Authorization": "Bearer " + key},
            json={"id": str(uuid4()), "events": [e]},
        )

    assert (
        post(
            {**event, "root_start": (now - timedelta(hours=25)).isoformat()}
        ).status_code
        == 422
    )
    assert post(event).status_code == 202
    assert post(event).status_code == 202
    assert post({**event, "duration_ms": 99}).status_code == 409
    assert (
        post(
            {
                "id": root,
                "trace": root,
                "kind": "workflow",
                "status": "success",
                "duration_ms": 30,
                "root_start": now.isoformat(),
            }
        ).status_code
        == 202
    )
    while process("demo"):
        pass
    trace = c.get("/v1/projects/demo/traces/" + root).json()
    assert len(trace["spans"]) == 1
    assert Decimal(trace["usd"]) == Decimal("0.0025")
    assert trace["priced"] == 1
    with scoped("demo") as db:
        assert db.execute(
            "select count(*) from event_receipts where trace=%s", (root,)
        ).fetchone() == (2,)


def test_key_rotation():
    c = login()
    path = "/v1/projects/demo/keys"
    key = c.post(path).json()["key"]
    prefix = key.split(".")[0]
    new = c.post(path + "/" + prefix + "/rotate")
    assert new.status_code == 200
    assert key not in c.get(path).text
    assert (
        c.post(
            "/v1/ingest/batches", headers={"Authorization": "Bearer " + key}, json={}
        ).status_code
        == 401
    )
    assert login("viewer").get(path).status_code == 403


def test_admin_reports():
    c = login()
    base = "/v1/projects/demo/"
    for path in ["export", "queue", "audit", "models", "tools", "incidents"]:
        assert c.get(base + path).is_success
    assert c.get(base + "traces?limit=0").status_code == 422
    assert c.get(base + "traces?start=2020-01-01T00:00:00Z").status_code == 422


def test_partial_attempts():
    from packages.domain.metrics import reconcile

    trace = {
        "id": "r",
        "kind": "workflow",
        "spans": [
            {"kind": "llm", "id": "a", "parent": "b", "reported_usd": "0.11"},
            {"kind": "llm", "id": "b", "parent": "a"},
            {"kind": "tool", "id": "c", "parent": "missing", "fee_usd": "0.01"},
        ],
    }
    reconcile(trace, {})
    assert trace["usd"] is None and trace["partial_usd"] == "0.12"
    assert trace["priced"] == 2 and trace["billable"] == 3
    assert [s["relationship"] for s in trace["spans"]] == [
        "cycle",
        "cycle",
        "missing parent",
    ]
