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


def reconcile(trace, rates):
    attempts = []
    nodes = {s["id"]: s for s in [trace, *trace["spans"]]}
    for s in nodes.values():
        chain = set()
        current = s
        while current.get("parent"):
            parent = current["parent"]
            if parent in chain:
                s["relationship"] = "cycle"
                break
            if parent not in nodes:
                s["relationship"] = "missing parent"
                break
            chain.add(parent)
            current = nodes[parent]
        usage = s.get("usage")
        reported = s.get("reported_usd")
        fee = s.get("fee_usd")
        if not usage and reported is None and fee is None and s["kind"] != "llm":
            continue
        value = None
        if reported is not None:
            value = Decimal(reported)
            s["price_source"] = "reported"
        elif usage and usage["model"] in rates:
            rate_id, fresh, cached, output = rates[usage["model"]]
            n = usage["input_tokens"] - (
                usage["cached_tokens"] if usage["cached_in_input"] else 0
            )
            value = (
                n * fresh
                + usage["cached_tokens"] * cached
                + usage["output_tokens"] * output
            ) / 1000000
            s["price_source"] = rate_id
        elif s["kind"] != "llm" and not usage:
            value = Decimal(0)
        if value is not None:
            value += Decimal(fee or "0")
            s["attempt_usd"] = str(value)
        attempts.append(value)
    priced = [price for price in attempts if price is not None]
    trace.update(
        priced=len(priced),
        billable=len(attempts),
        partial_usd=str(sum(priced)) if priced else None,
        usd=str(sum(priced)) if priced and len(priced) == len(attempts) else None,
    )
    return trace
