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
