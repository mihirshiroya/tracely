from decimal import Decimal
from math import ceil


def gate(trials, candidate, total=120, repetitions=3):
    if any(t.get("critical_violation") for t in trials):
        return {"decision": "fail", "reason": "critical violation"}
    rows = {(t["case"], t["variant"], t["repetition"]): t for t in trials}
    variants = ("baseline", candidate)
    pairs = []
    incomplete = {
        "decision": "inconclusive",
        "reason": "insufficient paired evidence or pricing",
    }
    if len(rows) != len(trials) or repetitions < 1:
        return incomplete
    for i in range(total):
        group = [[rows.get((i, v, r)) for r in range(repetitions)] for v in variants]
        if any(t is None or t.get("passed") is None for side in group for t in side):
            continue
        if any(
            t.get("usd") is None
            or t.get("latency_ms") is None
            or t.get("missing_evidence")
            for side in group
            for t in side
        ):
            return incomplete
        pairs.append((i, group))
    if len(pairs) < 100 or len(pairs) * 100 < 95 * total:
        return incomplete

    def summary(side):
        values = [t for _, group in pairs for t in group[side]]
        latency = sorted(t["latency_ms"] for t in values)
        return (
            sum(t["passed"] for t in values),
            latency[ceil(len(values) * 0.95) - 1],
            sum(Decimal(t["usd"]) for t in values),
        )

    b, l, c = summary(0)
    a, k, d = summary(1)
    if not l or not c:
        return incomplete
    failures = []
    if (b - a) * 100 > 2 * len(pairs) * repetitions:
        failures.append("pass rate")
    if k * 100 > 120 * l:
        failures.append("p95 latency")
    if d * 100 > 110 * c:
        failures.append("cost")
    return {
        "decision": "fail" if failures else "pass",
        "reason": ", ".join(failures) or "within thresholds",
        "pairs": len(pairs),
        "regressions": [
            i
            for i, (left, right) in pairs
            if sum(t["passed"] for t in left) > sum(t["passed"] for t in right)
        ],
    }
