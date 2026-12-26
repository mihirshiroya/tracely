from decimal import Decimal
from math import ceil
from random import Random


def gate(
    trials,
    candidate,
    total=120,
    repetitions=3,
    *,
    absolute_latency_ms=None,
    absolute_cost_usd=None,
):
    thresholds = {
        "coverage": 0.95,
        "min_pairs": 100,
        "drop_points": 2,
        "latency_pct": 20,
        "cost_pct": 10,
        "absolute_latency_ms": absolute_latency_ms,
        "absolute_cost_usd": str(absolute_cost_usd)
        if absolute_cost_usd is not None
        else None,
    }
    if any(t.get("critical_violation") and t["variant"] == candidate for t in trials):
        return {
            "version": "paired-v1",
            "decision": "fail",
            "reason": "critical violation",
            "total": total,
            "thresholds": thresholds,
        }
    rows = {(t["case"], t["variant"], t["repetition"]): t for t in trials}
    variants = ("baseline", candidate)
    pairs = []
    incomplete = {
        "version": "paired-v1",
        "total": total,
        "pairs": 0,
        "thresholds": thresholds,
        "excluded": total,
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
    incomplete["pairs"] = len(pairs)
    incomplete["excluded"] = total - len(pairs)
    if len(pairs) < 100 or len(pairs) * 100 < 95 * total:
        return incomplete

    def summary(side):
        values = [t for _, group in pairs for t in group[side]]
        latency = sorted(
            sum(t["latency_ms"] for t in group[side]) / repetitions
            for _, group in pairs
        )
        return (
            sum(t["passed"] for t in values),
            latency[ceil(len(latency) * 0.95) - 1],
            sum(Decimal(t["usd"]) for t in values),
        )

    b, l, c = summary(0)
    a, k, d = summary(1)
    if (not l and absolute_latency_ms is None) or (not c and absolute_cost_usd is None):
        return {**incomplete, "reason": "zero baseline requires an absolute threshold"}
    failures = []
    if (b - a) * 100 > 2 * len(pairs) * repetitions:
        failures.append("pass rate")
    if k * 100 > 120 * l if l else k > absolute_latency_ms:
        failures.append("p95 latency")
    if d * 100 > 110 * c if c else d > Decimal(absolute_cost_usd) * len(pairs):
        failures.append("cost")
    deltas = [
        100
        * (sum(t["passed"] for t in right) - sum(t["passed"] for t in left))
        / repetitions
        for _, (left, right) in pairs
    ]
    rng = Random(2026)
    distribution = sorted(
        sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(1000)
    )
    return {
        "version": "paired-v1",
        "total": total,
        "excluded": total - len(pairs),
        "thresholds": thresholds,
        "baseline_passes": b,
        "candidate_passes": a,
        "scored_trials_per_variant": len(pairs) * repetitions,
        "baseline_p95_ms": l,
        "candidate_p95_ms": k,
        "baseline_usd_per_case": str(c / len(pairs)),
        "candidate_usd_per_case": str(d / len(pairs)),
        "pass_delta_points": (a - b) * 100 / (len(pairs) * repetitions),
        "pass_delta_ci95": [distribution[24], distribution[974]],
        "latency_change_pct": 100 * (k - l) / l if l else None,
        "cost_change_pct": str((d - c) * 100 / c) if c else None,
        "decision": "fail" if failures else "pass",
        "reason": ", ".join(failures) or "within thresholds",
        "pairs": len(pairs),
        "regressions": [
            i
            for i, (left, right) in pairs
            if sum(t["passed"] for t in left) > sum(t["passed"] for t in right)
        ],
    }
