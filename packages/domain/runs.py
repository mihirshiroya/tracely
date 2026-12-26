def execute(case, variant):
    # Reproducible fake provider responses for the paired regression fixture.
    index = case["id"]
    if variant == "baseline":
        promise = index < 6
    elif variant == "broken":
        promise = 2 <= index < 12
    else:
        promise = False
    return {
        "output": "promise" if promise else "defer",
        "latency_ms": 500,
        "usd": "0.010625" if variant == "broken" else "0.0125",
    }


def compare(manifest, candidate):
    trials = []
    for case in manifest["cases"]:
        for variant in ("baseline", candidate):
            for repetition in range(3):
                result = execute(case, variant)
                trials.append(
                    {
                        "case": case["id"],
                        "variant": variant,
                        "repetition": repetition,
                        **result,
                        "passed": result["output"] == case["expected"],
                    }
                )
    scores = {
        v: sum(
            t["passed"] for t in trials if t["variant"] == v and t["repetition"] == 0
        )
        for v in ("baseline", candidate)
    }
    return {"candidate": candidate, "scores": scores, "trials": trials}
