from packages.domain.alerts import transition
from tests.test_access import login


def test_transitions():
    assert transition("resolved", [(50, 3)] * 2) == "open"
    assert transition("open", [(50, 1)] * 2) == "resolved"
    assert transition("open", [(49, 0)] * 2) == "open"
    assert login("viewer").get("/v1/projects/demo/export").status_code == 403
    assert login().get("/v1/projects/other/export").status_code == 404


def test_delivery():
    from uuid import uuid4

    import pytest

    from apps.worker.delivery import dispatch, webhook

    for endpoint in ["http://example.org", "https://127.0.0.1", "https://[::1]"]:
        with pytest.raises(ValueError):
            webhook(endpoint, b"{}", "test", "test")
    c = login()
    project = "alert-" + uuid4().hex
    c.post("/v1/projects/demo/projects", json={"name": project}).raise_for_status()
    url = "/v1/projects/" + project + "/deliveries"
    c.post(url + "/test").raise_for_status()
    c.post(url + "/test").raise_for_status()
    dispatch(project)
    data = c.get(url).json()
    assert len(data) == 1 and data[0]["status"] == "sent"


def test_multi_signal_incidents():
    from uuid import uuid4

    from psycopg.types.json import Jsonb

    from apps.api.access import scoped
    from packages.domain.alerts import maintain

    c = login()
    p = "rules-" + uuid4().hex
    c.post("/v1/projects/demo/projects", json={"name": p}).raise_for_status()
    c.put(
        "/v1/projects/" + p + "/settings",
        json={
            "min_requests": 1,
            "latency_ms": 50,
            "tool_error_percent": 5,
            "cost_usd": "0.05",
        },
    ).raise_for_status()
    with scoped(p) as db:
        for minute in (2, 7):
            uid = uuid4()
            db.execute(
                "insert into trace_registry(trace,started) values(%s,now()-%s*interval '1 minute')",
                (uid, minute),
            )
            root = {
                "id": str(uid),
                "kind": "workflow",
                "status": "success",
                "duration_ms": 100,
            }
            tool = {
                "id": str(uuid4()),
                "parent": str(uid),
                "kind": "tool",
                "status": "timeout",
                "fee_usd": "0.1",
            }
            for item in (root, tool):
                db.execute(
                    "insert into spans(trace,id,data) values(%s,%s,%s)",
                    (uid, item["id"], Jsonb(item)),
                )
        maintain(db)
        maintain(db)
        assert db.execute(
            "select count(*) from incidents where state='open'"
        ).fetchone() == (3,)
        assert db.execute("select count(*) from deliveries").fetchone() == (3,)


def test_queue_age_and_stale_timeout():
    from uuid import uuid4

    from apps.api.access import scoped
    from packages.domain.alerts import maintain
    from tests.test_operations import project

    c = login()
    path = project(c)
    c.put(
        path + "/settings", json={"stale_minutes": 5, "backlog_seconds": 30}
    ).raise_for_status()
    with scoped(path.split("/")[-1]) as db:
        uid = uuid4()
        db.execute("insert into trace_registry(trace,started) values(%s,now())", (uid,))
        db.execute(
            """insert into spans(trace,id,data,updated_at) values(%s,%s,'{"status":"running"}',now()-interval '6 minutes')""",
            (uid, uid),
        )
        db.execute(
            """insert into jobs(batch,digest,body,attempts,created) values(%s,'fixture','[]',5,now()-interval '1 minute')""",
            (uid,),
        )
        maintain(db)
        maintain(db)
        assert (
            db.execute("select data->>'status' from spans").fetchone()[0]
            == "incomplete"
        )
        assert db.execute(
            "select state from incidents where signal='queue_age'"
        ).fetchall() == [("open",)]
        assert db.execute("select count(*) from deliveries").fetchone()[0] == 1
