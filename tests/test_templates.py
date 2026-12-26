from uuid import uuid4

from fastapi.testclient import TestClient
from tracely.prompts import PromptResolver

from apps.api.main import app
from tests.test_access import login
from tests.test_operations import project


def test_typed_template():
    c = login()
    path = project(c)
    url = path + "/templates"
    values = {"order": "{amount}", "amount": 3, "approved": False}
    draft = {
        "template": "Check {order} for {amount} {approved}",
        "variables": {"order": "string", "amount": "integer", "approved": "boolean"},
        "rows": [{"external_id": "abc", "variables": values, "expected": "ok"}],
        "note": "Initial version",
        "consent": True,
    }
    preview = c.post(url, json=draft).raise_for_status().json()
    assert preview["preview"][0]["input"] == "Check {amount} for 3 false"
    assert not c.get(path + "/snapshots").json()
    for invalid in ["{order.value}", "{amount:02}", "{unknown}", "{{order}}"]:
        assert c.post(url, json={**draft, "template": invalid}).status_code == 422
    headers = {"Idempotency-Key": str(uuid4())}
    uid = c.post(url, json={**draft, "publish": True}, headers=headers).json()["id"]
    assert uid == preview["digest"]
    changed = {**draft, "previous": uid, "template": "New " + draft["template"]}
    assert (
        c.post(url, json={**changed, "publish": True}, headers=headers).status_code
        == 409
    )
    assert any(
        line.startswith("+New") for line in c.post(url, json=changed).json()["diff"]
    )
    assert c.get(path + "/snapshots/" + uid).json()["prompt"] == draft["template"]
    c.put(
        path + "/labels/staging", json={"snapshot": uid}, headers={"If-Match": "0"}
    ).raise_for_status()
    key = c.post(path + "/keys?scope=prompt").json()["key"]
    client = TestClient(app, headers={"Authorization": "Bearer " + key})
    resolver = PromptResolver(client, path.split("/")[-1])
    assert resolver.render_values("staging", values, "offline") == (
        "Check {amount} for 3 false",
        uid,
    )
    assert resolver.render_values("staging", {**values, "amount": True}, "offline") == (
        "offline",
        None,
    )


def test_pinned_runner_gate_and_stale_approval():
    from packages.runner.customer import work

    c = login()
    path = project(c)
    uid = c.post(
        path + "/snapshots", json={"prompt": "Verify {order}", "consent": True}
    ).json()["id"]
    data = {
        "snapshot": uid,
        "baseline": "a" * 40,
        "candidate": "a" * 40,
        "baseline_model": "model-v1",
        "candidate_model": "model-v2",
        "budget": "5",
        "max_per_trial": "0.01",
        "repetitions": 1,
    }
    headers = {"Idempotency-Key": str(uuid4())}
    run = (
        c.post(path + "/experiments", json=data, headers=headers)
        .raise_for_status()
        .json()["id"]
    )
    assert (
        c.post(
            path + "/experiments",
            json={**data, "candidate_model": "model-v3"},
            headers=headers,
        ).status_code
        == 409
    )
    token = c.post(path + "/keys?scope=runner").json()["key"]
    runner = TestClient(app, headers={"Authorization": "Bearer " + token})

    class Fake:
        def pinned(self, revision, model_revision, prompt, fixture, maximum):
            assert revision == "a" * 40 and model_revision in ("model-v1", "model-v2")
            return {
                "output": "defer",
                "model_revision": model_revision,
                "usd": "0.001",
                "latency_ms": 100,
            }

    assert work(runner, run, Fake()) == "completed"
    report = c.get(path + "/experiments/" + run).json()
    assert report["gate"]["decision"] == "pass"
    assert len(report["manifest"]["manifest_digest"]) == 64
    label = path + "/labels/production"
    for revision, code in [(0, 200), (1, 409)]:
        assert (
            c.put(
                label,
                json={"snapshot": uid, "approved_run": run},
                headers={"If-Match": str(revision)},
            ).status_code
            == code
        )
