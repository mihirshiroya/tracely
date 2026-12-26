from tests.test_access import login


def test_explorer():
    c = login("viewer")
    assert (
        c.get("/v1/projects/demo/traces/refund").json()["spans"][1]["status"]
        == "timeout"
    )
    assert c.get("/v1/projects/other/traces").status_code == 404
