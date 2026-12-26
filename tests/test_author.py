from tests.test_access import login

path = "/v1/projects/demo/snapshots"


def snapshot(c):
    result = c.post(
        path, json={"consent": True, "prompt": "Verify {order} before refund."}
    )
    assert result.status_code == 200
    return result.json()["id"]


def test_snapshot():
    c = login()
    assert c.post(path, json={"consent": False, "prompt": "{order}"}).status_code == 422
    assert (
        c.post(path, json={"consent": True, "prompt": "{order.info}"}).status_code
        == 422
    )
    uid = snapshot(c)
    assert snapshot(c) == uid
    assert login("viewer").get(path + "/" + uid).status_code == 403
    assert len(c.get(path + "/" + uid).json()["cases"]) == 120
