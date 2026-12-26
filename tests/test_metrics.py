from decimal import Decimal

from packages.domain.metrics import cost, summarize


def test_price():
    assert cost(800, 200, 100) == Decimal("0.0025")
    assert cost(800, 200, 100, "0.01") == Decimal("0.0125")
    assert summarize([])["error_rate"] is None
    assert (
        summarize(
            [
                {
                    "status": "success",
                    "duration_ms": 3200,
                    "spans": [
                        {"kind": "llm", "duration_ms": 2000},
                        {"kind": "llm", "duration_ms": 3000},
                    ],
                }
            ]
        )["p95"]
        == 3200
    )


def test_dashboard():
    from tests.test_access import login

    result = login("viewer").get("/v1/projects/demo/metrics").json()["demo"]
    assert result["tool_failures"] == 1
    assert Decimal(result["usd"]) == Decimal("0.0125")


def test_window_links():
    from tests.test_access import login
    from tests.test_ingest import submit
    from tests.worker_helpers import drain

    client = login()
    uid = submit()
    drain("demo")
    path = "/v1/projects/demo"
    metrics = client.get(path + "/metrics").json()["development"]
    assert sum(b["volume"] for b in metrics["series"]) == metrics["volume"]
    last = metrics["series"][-1]
    rows = client.get(
        path + "/traces",
        params={"start": last["start"], "end": last["end"], "limit": 500},
    ).json()
    assert any(r["id"] == uid for r in rows)
    assert sum(r["traffic"] == "development" for r in rows) == last["volume"]


def test_invocation_recovery():
    from packages.domain.metrics import invocation_summary

    summary = invocation_summary(
        [
            {"trace": "1", "invocation_id": "i", "status": "timeout", "attempt": 1},
            {"trace": "1", "invocation_id": "i", "status": "success", "attempt": 2},
        ]
    )
    assert (
        summary["successful_invocations"]
        == summary["invocations"]
        == summary["failed_attempts"]
        == 1
    )
