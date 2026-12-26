from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from tests.test_access import login
from tests.test_author import path, snapshot


def test_promote():
    c = login()
    uid = snapshot(c)
    url = "/v1/projects/demo/labels/test-" + uuid4().hex

    def update(_):
        return c.put(url, json={"snapshot": uid}, headers={"If-Match": "0"}).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(update, range(2))) == [200, 412]
    assert c.get(url).json()["revision"] == 1
    assert login("viewer").get(url).status_code == 403
    assert (
        login("engineer")
        .put(
            "/v1/projects/demo/labels/production",
            json={"snapshot": uid},
            headers={"If-Match": "0"},
        )
        .status_code
        == 403
    )
    assert (
        c.put(
            "/v1/projects/demo/labels/production",
            json={"snapshot": uid},
            headers={"If-Match": "0"},
        ).status_code
        == 409
    )


def test_import():
    c = login("engineer")
    payload = {
        "format": "csv",
        "content": "external_id,input,expected\na,Hi,defer\na,Bye,defer",
        "consent": True,
    }
    url = "/v1/projects/demo/imports"
    preview = c.post(url, json=payload).json()
    assert preview["errors"][0]["row"] == 3
    payload["content"] = "external_id,input,expected\na,Hi,defer"
    payload["publish"] = True
    uid = c.post(url, json=payload).json()["id"]
    assert c.get(path + "/" + uid).json()["cases"][0]["input"] == "Hi"
    assert (
        c.post(path + "/" + uid + "/runs/fixed").json()["gate"]["decision"]
        == "inconclusive"
    )


def test_prompt_key_resolution():
    from fastapi.testclient import TestClient
    from tracely.prompts import PromptResolver

    from apps.api.main import app

    c = login()
    name = "test-" + uuid4().hex
    uid = snapshot(c)
    assert c.put(
        "/v1/projects/demo/labels/" + name,
        json={"snapshot": uid},
        headers={"If-Match": "0"},
    ).is_success
    key = c.post("/v1/projects/demo/keys?scope=prompt").json()["key"]
    client = TestClient(app, headers={"Authorization": "Bearer " + key})
    resolver = PromptResolver(client, "demo")
    assert resolver.render(name, "123", "offline") == ("Verify 123 before refund.", uid)
    assert resolver.render("missing", "123", "offline") == ("offline", None)
    assert client.get(path + "/" + uid).status_code == 404


def test_provenance():
    from tests.test_ingest import submit
    from tests.worker_helpers import drain

    uid = submit()
    drain("demo")
    c = login()
    url = "/v1/projects/demo/traces/" + uid
    data = {
        "consent": True,
        "case": {
            "external_id": "order",
            "input": "Sanitized request",
            "expected": "defer",
        },
    }
    saved = c.post(url + "/cases", json=data).json()["id"]
    assert c.get(path + "/" + saved).json()["trace"] == uid
    assert c.delete(url).is_success
    assert c.get(path + "/" + saved).status_code == 410
    assert c.post(url + "/cases", json=data).status_code == 404
