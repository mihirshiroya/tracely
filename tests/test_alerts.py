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
