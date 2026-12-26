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


def advisory(content):
    """A local literal-evidence rubric, never used for a blocking gate."""
    evidence = content.get("evidence", "").strip()
    if not evidence:
        return {"reason": "missing evidence"}
    answer = content.get("answer", "").strip()
    if not answer or answer.endswith("?"):
        return {"reason": "no checkable claims"}
    sources = {"1": evidence}
    claims = []
    for text in answer.split(". "):
        claim = text.strip()
        if claim:
            claims.append(
                {"label": "supported", "source": "1", "quote": claim}
                if claim in evidence
                else {"label": "unsupported"}
            )
    return score(claims, sources)


def calibration(rows):
    tp = fp = fn = tn = abstain = 0
    for flagged, decision in rows:
        if decision == "abstain":
            abstain += 1
        elif flagged:
            if decision == "confirm":
                tp += 1
            else:
                fp += 1
        elif decision == "confirm":
            tn += 1
        else:
            fn += 1
    total = tp + fp + fn + tn + abstain
    return {
        "n": total,
        "abstentions": abstain,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "disagreement": fp + fn,
        "coverage": (total - abstain) / total if total else None,
    }
