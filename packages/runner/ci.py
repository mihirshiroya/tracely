"""Submit a frozen experiment and wait for the customer's runner."""

import argparse
import json
import os
import time
from pathlib import Path

import httpx


def submit(client, manifest, trigger, project, timeout):
    path = f"/v1/projects/{project}/experiments"
    end = time.monotonic() + timeout
    experiment = (
        client.post(path, json=manifest, headers={"Idempotency-Key": trigger})
        .raise_for_status()
        .json()["id"]
    )
    print(str(client.base_url).rstrip("/") + path + "/" + experiment, flush=True)
    while time.monotonic() < end:
        report = client.get(path + "/" + experiment).raise_for_status().json()
        if report["state"] == "completed":
            print(json.dumps(report["gate"]))
            return {"pass": 0, "fail": 1}.get(report["gate"]["decision"], 2)
        if report["state"] not in ("running", "queued"):
            return 2
        time.sleep(min(2, max(0, end - time.monotonic())))
    return 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("trigger", help="Unique UUID reused for retries")
    parser.add_argument("--project", default="demo")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    try:
        url = os.getenv("TRACELY_URL", "http://localhost:8000")
        with httpx.Client(
            base_url=url,
            headers={"Authorization": "Bearer " + os.environ["TRACELY_CI_KEY"]},
        ) as client:
            return submit(
                client,
                json.loads(args.manifest.read_text()),
                args.trigger,
                args.project,
                args.timeout,
            )
    except (ValueError, KeyError, OSError, httpx.HTTPError):
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
