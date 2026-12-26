from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from tests.test_access import login
from tests.worker_helpers import drain


def project(c):
    uid = "new-" + uuid4().hex
    c.post(
        "/v1/projects/demo/organizations", json={"name": uid, "initial": uid}
    ).raise_for_status()
    return "/v1/projects/" + uid


def test_members():
    c = login()
    path = project(c)
    target = {"subject": "dev-viewer"}
    invite = {**target, "role": "viewer"}
    c.post(path + "/invitations", json=invite).raise_for_status()
    c.post(path + "/members", json={**target, "action": "revoke"}).raise_for_status()
    viewer = login("viewer")
    accept = "/v1/invitations/" + path.split("/")[-1]
    assert viewer.post(accept).status_code == 404
    c.post(path + "/invitations", json=invite).raise_for_status()
    viewer.post(accept).raise_for_status()
    assert viewer.get(path + "/members").status_code == 403
    assert viewer.post(path + "/metrics/rebuild").status_code == 403
    c.post(path + "/members", json={**target, "action": "engineer"}).raise_for_status()
    assert viewer.get(path + "/experiments").is_success
    c.post(path + "/members", json={**target, "action": "remove"}).raise_for_status()
    assert viewer.get(path + "/traces").status_code == 404
    assert (
        c.post(
            path + "/members", json={"subject": "dev-admin", "action": "remove"}
        ).status_code
        == 403
    )


def test_rates_and_rebuild():
    c = login()
    path = project(c)
    key = c.post(path + "/keys").json()["key"]
    uid = str(uuid4())
    start = datetime.now(UTC) - timedelta(minutes=5)
    root = {
        "trace": uid,
        "id": uid,
        "root_start": start.isoformat(),
        "kind": "llm",
        "status": "success",
        "duration_ms": 18,
        "usage": {
            "model": "gpt-4o-mini",
            "input_tokens": 1000,
            "output_tokens": 0,
            "cached_tokens": 0,
        },
    }

    def ingest(event):
        c.post(
            "/v1/ingest/batches",
            headers={"Authorization": "Bearer " + key},
            json={"id": str(uuid4()), "events": [event]},
        ).raise_for_status()
        drain(path.split("/")[-1])

    def metrics():
        return c.get(path + "/metrics").raise_for_status().json()["development"]

    ingest(root)
    assert metrics()["usd"] is None
    rate = {
        "model": "gpt-4o-mini",
        "effective": start.isoformat(),
        "fresh": "3",
        "cached": "0",
        "output": "0",
    }
    rate_id = c.post(path + "/rates", json=rate).raise_for_status().json()["id"]
    assert c.post(path + "/rates", json=rate).status_code == 409
    assert Decimal(metrics()["usd"]) == Decimal("0.003")
    assert c.get(path + "/traces/" + uid).json()["price_source"] == rate_id
    c.post(
        path + "/rates",
        json={
            **rate,
            "fresh": "7",
            "effective": (start + timedelta(seconds=1)).isoformat(),
        },
    ).raise_for_status()
    assert Decimal(metrics()["usd"]) == Decimal("0.003")
    ingest({**root, "revision": 2, "reported_usd": "0.02", "duration_ms": 92})
    assert metrics()["p95"] == 92
    assert c.post(path + "/metrics/rebuild").json()["queued"] == 1
    assert Decimal(metrics()["usd"]) == Decimal("0.02")
    assert not any(r["id"] == rate_id for r in c.get("/v1/projects/demo/rates").json())


def test_publication_and_reconciliation():
    c = login()
    path = project(c)
    headers = {"Idempotency-Key": str(uuid4())}
    draft = {"prompt": "Order {order}", "consent": True}
    sid = c.post(path + "/snapshots", json=draft, headers=headers).json()["id"]
    assert (
        c.post(
            path + "/snapshots",
            json={**draft, "prompt": "Other {order}"},
            headers=headers,
        ).status_code
        == 409
    )
    rule = path + "/publication-rules/staging"
    config = {
        "snapshot": sid,
        "baseline": "a" * 40,
        "candidate": "b" * 40,
        "budget": "1",
        "max_per_trial": "1",
        "repetitions": 1,
    }
    c.put(rule, json=config).raise_for_status()
    label = path + "/labels/staging"

    def publish():
        return c.put(label, json={"snapshot": sid}, headers={"If-Match": "0"})

    uid = publish().raise_for_status().json()["experiment"]
    assert publish().status_code == 412
    assert len(c.get(path + "/experiments").json()) == 1
    c.delete(rule).raise_for_status()
    runner = c.post(path + "/keys?scope=runner").json()["key"]
    auth = {"Authorization": "Bearer " + runner}

    def claim():
        return c.post("/v1/runner/" + uid + "/claim", headers=auth).json()["token"]

    token = claim()
    assert c.get(path + "/reservations").json()[0]["token"] == token
    run = path + "/experiments/" + uid
    resolution = {
        "token": token,
        "decision": "not_dispatched",
        "usd": "0",
        "reference": "receipt-1",
    }
    c.post(run + "/settle", json=resolution).raise_for_status()
    assert c.post(run + "/settle", json=resolution).status_code == 409
    next_token = claim()
    assert next_token != token
    c.post(
        run + "/settle",
        json={**resolution, "decision": "charged", "usd": "0.5", "token": next_token},
    ).raise_for_status()
    status = c.get(run).json()
    assert Decimal(status["spent"]) == Decimal("0.5") and not Decimal(
        status["reserved"]
    )
    assert status["completed"] == 1 and status["state"] == "budget_stopped"
    assert c.get(run + "/results").json()[0]["score"]["passed"] is None


def test_project_dispatch_limits_and_pairs():
    c = login()
    path = project(c)
    sid = c.post(
        path + "/imports",
        json={
            "publish": True,
            "format": "jsonl",
            "consent": True,
            "content": '{"external_id":"one","input":"example","tags":["support"],"expected":"yes"}',
        },
    ).json()["id"]
    config = {
        "snapshot": sid,
        "baseline": "a" * 40,
        "candidate": "b" * 40,
        "budget": "3",
        "max_per_trial": "1",
        "repetitions": 1,
    }

    def create():
        return c.post(
            path + "/experiments",
            json=config,
            headers={"Idempotency-Key": str(uuid4())},
        ).json()["id"]

    run, other = create(), create()
    runner = c.post(path + "/keys?scope=runner").json()["key"]
    auth = {"Authorization": "Bearer " + runner}

    def claim(uid):
        return (
            c.post("/v1/runner/" + uid + "/claim", headers=auth)
            .raise_for_status()
            .json()
        )

    def submit(item):
        baseline = item["revision"] == config["baseline"]
        response = c.post(
            "/v1/runner/" + run + "/submit",
            headers=auth,
            json={
                "token": item["token"],
                "output": "yes" if baseline else "no",
                "usd": "0.5",
                "latency_ms": 1 if baseline else 2,
                "usage": {"input_tokens": 12},
            },
        )
        assert response.is_success and "_fingerprint" not in response.text

    c.put(path + "/settings", json={"concurrent_calls": 1}).raise_for_status()
    first = claim(run)
    assert claim(other)["reason"] == "concurrency"
    submit(first)
    c.put(path + "/settings", json={"calls_per_minute": 1}).raise_for_status()
    assert claim(other)["reason"] == "rate"
    c.put(path + "/settings", json={"daily_usd": "1"}).raise_for_status()
    assert claim(other)["reason"] == "daily budget"
    c.put(path + "/settings", json={"daily_usd": "1.50"}).raise_for_status()
    submit(claim(run))
    pairs = path + "/experiments/" + run + "/pairs"
    assert c.get(pairs + "?tag=other").json() == []
    row = c.get(pairs + "?tag=support").json()[0]
    assert row["regression"] and row["output_changed"] and row["latency_delta_ms"] == 1
    assert row["candidate"]["usage"]["input_tokens"] == 12
    assert "_fingerprint" not in str(row)


def test_environment_boundary():
    c = login()
    root = project(c)
    name = "stage-" + uuid4().hex
    data = {"name": name, "environment": "staging"}
    c.post(root + "/environments", json=data).raise_for_status()
    assert (
        c.post(root + "/environments", json={**data, "name": "x" + name}).status_code
        == 409
    )
    stage = "/v1/projects/" + name
    assert "staging" in c.get(stage + "/metrics").json()
    assert "development" in c.get(root + "/metrics").json()
    assert login("viewer").get(stage + "/health").status_code == 404
    assert c.get(stage + "/health").json()["recent_traces"] == 0
    assert c.post(stage + "/queue/" + str(uuid4()) + "/replay").status_code == 409
    assert (
        c.post(
            stage + "/environments",
            json={"name": "y" + name, "environment": "production"},
        ).status_code
        == 403
    )
    assert any(
        row["id"] == name and row["group"] == root.split("/")[-1]
        for row in c.get("/session").json()["projects"]
    )


def test_out_of_order_minutes():
    c = login()
    path = project(c)
    key = c.post(path + "/keys").json()["key"]
    start = datetime.now(UTC)
    events = []
    for minutes in [2, 60, 20]:
        uid = str(uuid4())
        events.append(
            {
                "id": uid,
                "trace": uid,
                "root_start": (start - timedelta(minutes=minutes)).isoformat(),
                "kind": "workflow",
                "status": "success",
            }
        )
    c.post(
        "/v1/ingest/batches",
        headers={"Authorization": "Bearer " + key},
        json={"id": str(uuid4()), "events": events},
    ).raise_for_status()
    drain(path.split("/")[-1])
    c.post(path + "/metrics/rebuild").raise_for_status()
    assert c.get(path + "/metrics").json()["development"]["volume"] == 3


def test_advanced_filters_and_spend():
    c = login()
    path = project(c)
    key = c.post(path + "/keys").json()["key"]
    trace = str(uuid4())
    event = {
        "trace": trace,
        "id": trace,
        "kind": "workflow",
        "name": "support",
        "status": "success",
        "duration_ms": 56,
        "tags": ["refund"],
        "release_sha": "a" * 40,
    }
    tool = {
        "id": str(uuid4()),
        "trace": trace,
        "parent": trace,
        "kind": "tool",
        "name": "order",
        "status": "timeout",
        "fee_usd": "0.01",
    }
    model = {
        "id": str(uuid4()),
        "trace": trace,
        "parent": trace,
        "kind": "llm",
        "status": "success",
        "reported_usd": "0.10",
        "usage": {
            "model": "fixture",
            "input_tokens": 1,
            "cached_tokens": 0,
            "output_tokens": 2,
        },
    }
    c.post(
        "/v1/ingest/batches",
        headers={"Authorization": "Bearer " + key},
        json={"id": str(uuid4()), "events": [event, tool, model]},
    ).raise_for_status()
    drain(path.split("/")[-1])
    params = {
        "trace_id": trace,
        "tool": "order",
        "status": "success",
        "version": "aaa",
        "model": "fixture",
        "latency": 56,
        "minimum_usd": "0.11",
        "workflow": "support",
        "tag": "refund",
        "limit": 1,
    }
    assert (
        c.get(path + "/traces", params=params).raise_for_status().json()[0]["id"]
        == trace
    )
    for changed in [
        {"latency": 57},
        {"minimum_usd": "0.12"},
        {"tag": "search"},
        {"model": "unknown"},
    ]:
        assert c.get(path + "/traces", params={**params, **changed}).json() == []
    assert (
        login("viewer").get("/v1/projects/demo/traces?score_below=0.5").status_code
        == 403
    )
    group = c.get(path + "/spend?dimension=workflow").json()["groups"][0]
    assert Decimal(group["reported"]) == Decimal("0.1") and Decimal(
        group["fees"]
    ) == Decimal("0.01")
