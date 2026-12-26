from packages.domain.gate import gate
from tests.test_access import login
from tests.test_author import path, snapshot


def test_gate():
    c = login()
    url = path + "/" + snapshot(c) + "/runs/"
    broken = c.post(url + "broken").json()["gate"]
    assert broken["decision"] == "fail" and len(broken["regressions"]) == 6
    assert c.post(url + "fixed").json()["gate"]["decision"] == "pass"
    assert gate([], "fixed")["decision"] == "inconclusive"
    rows = [
        {
            "case": i,
            "variant": v,
            "repetition": 0,
            "latency_ms": 100 if v == "baseline" else 120,
            "usd": "1" if v == "baseline" else "1.1",
            "passed": v == "baseline" or i >= 2,
        }
        for v in ("baseline", "fixed")
        for i in range(100)
    ]
    assert gate(rows, "fixed", 100, 1)["decision"] == "pass"
    rows[0]["usd"] = None
    assert gate(rows, "fixed", 100, 1)["decision"] == "inconclusive"
