def evaluate(case, output, tools):
    verdict = None
    reason = "missing context"
    if output is not None and "expected" in case:
        verdict = output == case["expected"]
        reason = "match" if verdict else "output mismatch"
        required = case.get("required_tools", [])
        forbidden = case.get("forbidden_tools", [])
        ordered = case.get("ordered_tools", [])
        if tools is None and (required or forbidden or ordered):
            verdict = None
            reason = "missing tool context"
        elif tools is not None:
            sequence = iter(tools)
            if (
                not set(required).issubset(tools)
                or set(forbidden).intersection(tools)
                or not all(tool in sequence for tool in ordered)
            ):
                verdict = False
                reason = "tool policy"
    return {
        "version": 1,
        "passed": verdict,
        "reason": reason,
        "score": int(verdict) if verdict is not None else None,
    }
