from tests.test_access import login
from tests.test_author import path, snapshot


def test_runs():
    c = login()
    url = path + "/" + snapshot(c) + "/runs/broken"
    result = c.post(url).json()
    assert result["scores"] == {"baseline": 114, "broken": 110}
    assert len(result["trials"]) == 720
    assert c.post(url).json() == result
