"""Synthetic load for an isolated local Compose stack only."""

import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import psycopg


def p95(values):
    return round(sorted(values)[math.ceil(len(values) * 0.95) - 1] * 1000, 2)


def main():
    if os.getenv("COMPOSE_PROJECT_NAME", "").startswith("qualification_") is False:
        raise RuntimeError("Use a fresh qualification stack")
    with httpx.Client(
        base_url="http://127.0.0.1:58000",
        headers={"origin": "http://localhost:5173"},
        timeout=90,
    ) as client:
        sid = client.post("/dev/login/admin").raise_for_status().cookies["sid"]
        headers = {"Cookie": "sid=" + sid}
        project = "load-" + uuid4().hex
        client.post(
            "/v1/projects/demo/projects", headers=headers, json={"name": project}
        ).raise_for_status()
        path = "/v1/projects/" + project
        key = (
            client.post(path + "/keys", headers=headers)
            .raise_for_status()
            .json()["key"]
        )
        client.put(
            path + "/settings", headers=headers, json={"quota": 3000, "capture": True}
        ).raise_for_status()
        auth = {"Authorization": "Bearer " + key}
        local = threading.local()

        def send():
            root = str(uuid4())
            events = [
                {
                    "id": str(uuid4()) if i else root,
                    "trace": root,
                    "parent": root if i else None,
                    "kind": "tool" if i else "workflow",
                    "status": "success",
                    "duration_ms": 10,
                    "content": {
                        "answer": "dummy sample " * 150,
                        "evidence": "test data " * 190,
                    },
                }
                for i in range(20)
            ]
            payload = json.dumps({"id": str(uuid4()), "events": events}).encode()
            if not hasattr(local, "db"):
                local.db = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
            start = time.monotonic()
            client.post(
                "/v1/ingest/batches", headers=auth, content=payload
            ).raise_for_status()
            ack = time.monotonic() - start
            while (
                local.db.execute(
                    "select count(*) from spans where project_id=%s and trace=%s",
                    (project, root),
                ).fetchone()[0]
                != 20
            ):
                if time.monotonic() - start > 30:
                    raise RuntimeError("worker timeout")
                time.sleep(0.05)
            return ack, root, len(payload) // 20, time.monotonic() - start

        missed = False
        for rate, seconds in ((50, 60), (250, 300)):
            jobs = []
            start = time.monotonic()
            with ThreadPoolExecutor(12) as pool:
                for i in range(rate * seconds // 20):
                    time.sleep(max(0, start + i * 20 / rate - time.monotonic()))
                    jobs.append(pool.submit(send))
                    if i and i * 20 % (rate * 60) == 0:
                        print(
                            "Completed",
                            20 * sum(j.done() for j in jobs),
                            "spans",
                            flush=True,
                        )
            elapsed = time.monotonic() - start
            timings = [j.result() for j in jobs]
            count = len(timings) * 20
            if (
                elapsed > seconds + 5
                or p95([t[0] for t in timings]) >= 300
                or p95([t[3] for t in timings]) >= 5000
            ):
                missed = True
                print("Performance target missed", file=sys.stderr)
            print(
                "target",
                rate,
                "spans",
                count,
                "seconds",
                round(elapsed, 2),
                "bytes/span",
                timings[0][2],
                "ack p95 ms",
                p95([t[0] for t in timings]),
                "DB visibility p95 ms",
                p95([t[3] for t in timings]),
                flush=True,
            )

        def dashboard(_):
            start = time.monotonic()
            volume = (
                client.get(path + "/metrics", headers=headers)
                .raise_for_status()
                .json()["development"]["volume"]
            )
            assert volume == 3900
            return time.monotonic() - start

        with ThreadPoolExecutor(20) as pool:
            latency = p95(list(pool.map(dashboard, range(20))))
            print("20 concurrent dashboard requests p95 ms", latency, flush=True)
        if missed or latency >= 2000:
            raise SystemExit("Local performance targets missed")


if __name__ == "__main__":
    main()
