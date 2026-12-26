from decimal import Decimal
from math import ceil


def cost(fresh: int, cached: int, output: int, fee: str = "0") -> Decimal:
    return (
        Decimal(2) * fresh + Decimal("0.50") * cached + Decimal(8) * output
    ) / 1000000 + Decimal(fee)


def summarize(rows):
    completed = [r for r in rows if r["status"] in ("success", "error")]
    observations = sorted(
        r["duration_ms"] for r in completed if r["duration_ms"] is not None
    )
    return {
        "volume": len(rows),
        "error_rate": sum(r["status"] == "error" for r in completed) / len(completed)
        if completed
        else None,
        "samples": len(observations),
        "tool_failures": sum(
            s["kind"] == "tool" and s["status"] in ("timeout", "error")
            for r in rows
            for s in r["spans"]
        ),
        "usd": str(sum(Decimal(r["usd"]) for r in rows))
        if rows and all(r.get("usd") is not None for r in rows)
        else None,
        **{
            f"p{p}": observations[ceil(len(observations) * p / 100) - 1]
            if observations
            else None
            for p in (50, 95, 99)
        },
    }
