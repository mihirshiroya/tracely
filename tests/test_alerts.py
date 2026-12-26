from packages.domain.alerts import transition
from tests.test_access import login


def test_transitions():
    assert transition("resolved", [(50, 3)] * 2) == "open"
    assert transition("open", [(50, 1)] * 2) == "resolved"
    assert transition("open", [(49, 0)] * 2) == "open"
    assert login("viewer").get("/v1/projects/demo/export").status_code == 403
    assert login().get("/v1/projects/other/export").status_code == 404
