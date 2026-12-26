def score(claims, sources):
    if not sources:
        return {"reason": "missing evidence"}
    if not claims:
        return {"reason": "no checkable claims"}
    counts = {"supported": 0, "contradicted": 0, "unsupported": 0}
    for c in claims:
        label = c.get("label")
        quote = c.get("quote")
        if label not in counts or (
            label != "unsupported"
            and (not quote or quote not in sources.get(c.get("source"), ""))
        ):
            return {"reason": "invalid response"}
        counts[label] += 1
    return {**counts, "score": counts["supported"] / len(claims)}
