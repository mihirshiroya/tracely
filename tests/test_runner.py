from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from packages.domain.checks import evaluate
from tests.test_access import login
from tests.test_author import snapshot


def test_checks():
    case = {
        "expected": "ok",
        "required_tools": ["get"],
        "ordered_tools": ["get", "end"],
        "forbidden_tools": ["delete"],
    }
    assert evaluate(case, "ok", None)["passed"] is None
    assert evaluate(case, "ok", ["get", "x", "end"])["passed"]
    assert not evaluate(case, "ok", ["end", "get"])["passed"]
    assert not evaluate(case, "ok", ["get", "delete", "end"])["passed"]


def test_reservation():
    c = login()
    sid = snapshot(c)
    path = "/v1/projects/demo/experiments"
    body = {
        "snapshot": sid,
        "baseline": "a" * 40,
        "candidate": "b" * 40,
        "budget": "0.01",
        "max_per_trial": "0.01",
        "repetitions": 1,
    }
    headers = {"Idempotency-Key": str(uuid4())}
    r = c.post(path, json=body, headers=headers).json()
    assert c.post(path, json=body, headers=headers).json()["id"] == r["id"]
    token = c.post("/v1/projects/demo/keys?scope=runner").json()["key"]
    auth = {"Authorization": "Bearer " + token}
    base = "/v1/runner/" + r["id"]
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: c.post(base + "/claim", headers=auth), range(2))
        )
    claimed = [
        res.json()
        for res in responses
        if res.status_code == 200 and res.json().get("token")
    ]
    assert len(claimed) == 1
    result = {
        "token": claimed[0]["token"],
        "latency_ms": 100,
        "usd": "0.01",
        "output": "defer",
        "tools": [],
    }
    for _ in range(2):
        assert c.post(base + "/submit", headers=auth, json=result).is_success
    report = c.get(path + "/" + r["id"]).json()
    assert report["completed"] == 1 and report["state"] == "budget_stopped"
    assert c.post(path + "/" + r["id"] + "/resume", json={"maximum": "2"}).is_success
    assert len(c.get(path + "/" + r["id"] + "/results").json()) == 1
    assert c.post(base + "/claim", headers=auth).json()["token"] != claimed[0]["token"]
    assert c.post("/v1/ingest/batches", headers=auth, json={}).status_code == 401


def test_customer_workflow():
    from fastapi.testclient import TestClient

    from apps.api.main import app
    from packages.runner.ci import submit
    from packages.runner.customer import work

    c = login()
    path = "/v1/projects/demo"
    uid = c.post(
        path + "/imports",
        json={
            "publish": True,
            "consent": True,
            "format": "jsonl",
            "content": '{"external_id":"a","input":"order-1","expected":"defer"}',
        },
    ).json()["id"]
    body = {
        "snapshot": uid,
        "baseline": "a" * 40,
        "candidate": "b" * 40,
        "budget": "1",
        "max_per_trial": "0.1",
        "repetitions": 2,
    }
    trigger = str(uuid4())
    run = c.post(
        path + "/experiments", json=body, headers={"Idempotency-Key": trigger}
    ).json()["id"]

    def client(scope):
        key = c.post(path + "/keys?scope=" + scope).json()["key"]
        return TestClient(app, headers={"Authorization": "Bearer " + key})

    count = []

    def workflow(revision, text, fixture, maximum):
        count.append(revision)
        assert text == "order-1"
        return {"output": "defer", "latency_ms": 20, "usd": "0.01"}

    runner = client("runner")
    assert work(runner, run, workflow) == "completed"
    assert work(runner, run, workflow) == "completed"
    assert len(count) == 4
    assert submit(client("ci"), body, trigger, "demo", 5) == 2


def test_json_checks():
    import pytest

    from packages.domain.checks import validate_schema

    case = {
        "expected": "JSON",
        "output_schema": {
            "type": "object",
            "properties": {"price": {"type": "number"}},
            "required": ["price"],
            "additionalProperties": False,
        },
    }
    assert evaluate(case, '{"price":0}', [])["passed"]
    assert not evaluate(case, '{"price":null}', [])["passed"]
    assert not evaluate(case, "bad", [])["passed"]
    with pytest.raises(ValueError):
        validate_schema({"$ref": "https://example.com/schema"})
