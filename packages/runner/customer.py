"""Client-side runner. Only the calling process supplies and executes a workflow."""

import time

import httpx


def work(client, experiment, workflow):
    path = f"/v1/runner/{experiment}"
    while True:
        claim = client.post(path + "/claim").raise_for_status().json()
        if "token" not in claim:
            return claim["state"]
        start = time.monotonic()
        # On ambiguous failures leave the reservation intact for reconciliation.
        args = (claim["input"], claim["fixture"], claim["maximum"])
        if claim.get("model_revision") and hasattr(workflow, "pinned"):
            result = workflow.pinned(claim["revision"], claim["model_revision"], *args)
        else:
            result = workflow(claim["revision"], *args)
        payload = {
            "latency_ms": round(1000 * (time.monotonic() - start)),
            **result,
            "token": claim["token"],
        }
        for attempt in range(3):
            try:
                client.post(path + "/submit", json=payload).raise_for_status()
                break
            except httpx.TransportError:
                if attempt == 2:
                    raise
                time.sleep(0.25 * 2**attempt)


def work_pending(client, workflow):
    """Run one batch of available experiments using a customer-supplied callback."""
    ids = client.get("/v1/runner/pending").raise_for_status().json()
    return {uid: work(client, uid, workflow) for uid in ids}
