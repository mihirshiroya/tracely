from datetime import timedelta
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
        "tool_failures": sum(r.get("tool_failures", 0) for r in rows)
        + sum(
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
        prices = rates(s.get("offset_ms", 0)) if callable(rates) else rates
        if reported is not None:
            value = Decimal(reported)
            s["price_source"] = "reported"
        elif usage and usage["model"] in prices:
            rate_id, fresh, cached, output = prices[usage["model"]]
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


def rate_history(db):
    return db.execute("""select model,id,fresh,cached,output,valid * tstzrange(null,
    (select min(effective) from project_rates p where p.model=r.model),'[)') from rate_cards r
    union all select model,id::text,fresh,cached,output,
    tstzrange(effective,lead(effective) over(partition by model order by effective),'[)')
    from project_rates order by 6""").fetchall()


def prices_at(cards, started):
    def resolve(offset):
        when = started + timedelta(milliseconds=offset)
        return {model: values for model, *values, valid in cards if when in valid}

    return resolve


def invocation_summary(rows):
    groups = {}
    for index, row in enumerate(rows):
        key = (row.get("trace"), row.get("invocation_id") or row.get("id") or index)
        groups.setdefault(key, []).append(row)
    outcomes = [
        max(items, key=lambda r: (r.get("attempt", 1), r.get("offset_ms", 0)))["status"]
        for items in groups.values()
    ]
    return {
        "invocations": len(groups),
        "successful_invocations": outcomes.count("success"),
        "failed_attempts": sum(r["status"] in ("error", "timeout") for r in rows),
        "unpriced": sum(r.get("usd") is None for r in rows),
    }
