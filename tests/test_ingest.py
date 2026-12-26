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
    from apps.worker.__main__ import process

    uid = submit()
    while process("demo"):
        pass
    with scoped("demo") as db:
        assert db.execute(
            "select count(*) from spans where trace=%s", (uid,)
        ).fetchone() == (1,)
        assert db.execute(
            "select body from jobs where batch=%s", (uid,)
        ).fetchone() == (None,)
