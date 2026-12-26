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


def test_boundary_coverage():
    rows = [
        {
            "case": i,
            "variant": v,
            "repetition": 0,
            "latency_ms": 100,
            "usd": "1",
            "passed": True,
        }
        for i in range(114)
        for v in ("baseline", "candidate")
    ]
    result = gate(rows, "candidate", 120, 1)
    assert result["decision"] == "pass" and result["excluded"] == 6
    assert result["pass_delta_ci95"] == [0, 0]
    assert gate(rows[:-2], "candidate", 120, 1)["decision"] == "inconclusive"
    rows[-1]["critical_violation"] = True
    assert gate(rows, "candidate", 121, 1)["decision"] == "fail"


def test_absolute_limits_for_zero_baselines():
    rows = [
        {
            "variant": v,
            "case": i,
            "passed": True,
            "repetition": 0,
            "latency_ms": 0 if v == "baseline" else 100,
            "usd": "0" if v == "baseline" else "0.1",
        }
        for i in range(100)
        for v in ("baseline", "candidate")
    ]
    assert gate(rows, "candidate", 100, 1)["decision"] == "inconclusive"
    result = gate(
        rows, "candidate", 100, 1, absolute_cost_usd="0.1", absolute_latency_ms=100
    )
    assert result["decision"] == "pass" and result["cost_change_pct"] is None
    assert (
        gate(
            rows, "candidate", 100, 1, absolute_cost_usd="0.09", absolute_latency_ms=100
        )["decision"]
        == "fail"
    )
