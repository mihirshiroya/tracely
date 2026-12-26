from uuid import uuid4

from apps.api.access import scoped
from tests.test_access import login


def submit():
    c = login()
    key = c.post("/v1/projects/demo/keys").json()["key"]
    url = "/v1/ingest/batches"
    headers = {"authorization": "Bearer " + key}
    uid = str(uuid4())
    batch = {
        "id": uid,
        "events": [
            {
                "id": uid,
                "trace": uid,
                "kind": "workflow",
                "status": "success",
                "duration_ms": 510,
                "secret": "canary",
                "content": {"answer": "canary"},
            }
        ],
    }

    def send():
        return c.post(url, headers=headers, json=batch)

    first = send()
    assert first.status_code == 202
    assert send().json() == first.json()
    batch["events"][0]["duration_ms"] = 800
    assert send().status_code == 409
    assert c.post(url, headers=headers, json={}).status_code == 422
    assert c.post(url, headers=headers, content=b"x" * 1048577).status_code == 413
    return uid


def test_ingest():
    uid = submit()
    with scoped("demo") as db:
        assert "canary" not in str(
            db.execute("select body from jobs where batch=%s", (uid,)).fetchall()
        )


def test_worker():
    from tests.worker_helpers import drain

    uid = submit()
    drain("demo")
    with scoped("demo") as db:
        assert "canary" not in str(
            db.execute("select data from spans where trace=%s", (uid,)).fetchall()
        )
    with scoped("demo") as db:
        assert db.execute(
            "select count(*) from spans where trace=%s", (uid,)
        ).fetchone() == (1,)
        assert db.execute(
            "select body from jobs where batch=%s", (uid,)
        ).fetchone() == (None,)


def test_duplicate_events_and_replay():
    from tests.worker_helpers import drain

    c = login()
    project = "replay-" + uuid4().hex
    c.post("/v1/projects/demo/projects", json={"name": project}).raise_for_status()
    path = "/v1/projects/" + project
    key = c.post(path + "/keys").json()["key"]
    uid = str(uuid4())
    event = {
        "id": uid,
        "trace": uid,
        "kind": "workflow",
        "status": "success",
        "content": {"answer": "private"},
    }

    def publish(events):
        return c.post(
            "/v1/ingest/batches",
            headers={"authorization": "Bearer " + key},
            json={"id": str(uuid4()), "events": events},
        )

    assert publish([event, {**event, "status": "error"}]).status_code == 409
    assert publish([event, event]).status_code == 202
    drain(project)
    failed = str(uuid4())
    with scoped(project) as db:
        assert db.execute("select count(*) from spans").fetchone()[0] == 1
        db.execute(
            "insert into jobs(batch,body,attempts,digest) values(%s,'[]',5,'fixture')",
            (failed,),
        )
    assert c.get(path + "/health").json()["dead_letters"] == [failed]
    c.post(path + "/queue/" + failed + "/replay").raise_for_status()
    drain(project)
    assert not c.get(path + "/health").json()["dead_letters"]


def test_receipt_status_without_trace_read():
    from fastapi.testclient import TestClient

    from apps.api.main import app
    from tests.worker_helpers import drain

    admin = login()
    key = admin.post("/v1/projects/demo/keys").json()["key"]
    client = TestClient(app, headers={"authorization": "Bearer " + key})
    uid = str(uuid4())
    reply = client.post(
        "/v1/ingest/batches",
        json={
            "id": str(uuid4()),
            "events": [
                {"trace": uid, "id": uid, "status": "success", "kind": "workflow"}
            ],
        },
    ).json()
    path = "/v1/ingest/receipts/" + reply["receipt"]
    drain("demo")
    assert client.get(path).json() == {"state": "processed"}
    assert client.get("/v1/projects/demo/traces/" + uid).status_code == 404
    assert admin.get(path).status_code == 401
