"""Send one synthetic trace and check processing using an opaque receipt."""

import os
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def verify(client, timeout=15):
    uid = str(uuid4())
    response = client.post(
        "/v1/ingest/batches",
        json={
            "id": str(uuid4()),
            "events": [
                {
                    "trace": uid,
                    "id": uid,
                    "kind": "workflow",
                    "name": "support",
                    "tags": ["test"],
                    "status": "success",
                    "duration_ms": 2,
                },
                {
                    "trace": uid,
                    "parent": uid,
                    "id": str(uuid4()),
                    "kind": "tool",
                    "name": "order",
                    "status": "success",
                    "duration_ms": 1,
                },
            ],
        },
    )
    response.raise_for_status()
    receipt = response.json()["receipt"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = (
            client.get("/v1/ingest/receipts/" + receipt)
            .raise_for_status()
            .json()["state"]
        )
        if state == "processed":
            return uid
        if state == "failed":
            break
        time.sleep(0.25)
    return None


def main():
    base = os.environ.get("TRACELY_URL", "http://localhost:8000")
    target = urlsplit(base)
    if target.scheme != "https" and not (
        target.scheme == "http" and target.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        print("Use HTTPS or local loopback")
        return 2
    try:
        with httpx.Client(
            base_url=base,
            headers={"Authorization": "Bearer " + os.environ["TRACELY_KEY"]},
            timeout=5,
        ) as client:
            uid = verify(client)
    except (KeyError, ValueError, httpx.HTTPError):
        print("Check the collector address and ingestion key")
        return 2
    if uid:
        print("Synthetic trace processed", uid)
        return 0
    print("Check the project queue")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
