from packages.domain.judge import score
from tests.test_access import login


def test_review():
    assert "score" not in score([], {})
    assert "score" not in score(
        [{"label": "supported", "quote": "fake", "source": "x"}], {"x": "real"}
    )
    url = "/v1/projects/demo/review"
    assert login("viewer").get(url).status_code == 403
    c = login("reviewer")
    assert c.get(url).json()["unsupported"] == 1
    assert c.post(url + "/confirm").is_success
