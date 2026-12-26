import asyncio
import contextvars
import functools
import inspect
import queue
import random
import threading
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx


class Monitor:
    def __init__(self, url, key, capacity=512):
        self.url = url
        self.key = key
        self.drops = 0
        self.queue: queue.Queue = queue.Queue(max(1, capacity))
        self.parent: contextvars.ContextVar = contextvars.ContextVar(
            "parent", default=None
        )
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.export, daemon=True)
        self.worker.start()

    def send(self, event):
        body = {"id": str(uuid4()), "events": [event]}
        for i in range(3):
            try:
                response = httpx.post(
                    self.url + "/v1/ingest/batches",
                    json=body,
                    headers={"Authorization": "Bearer " + self.key},
                    timeout=2,
                )
                if response.status_code == 202:
                    return
                if response.status_code < 500 and response.status_code != 429:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(random.uniform(0.05, 0.2) * 2**i)
        self.drops += 1

    def export(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                event = self.queue.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                self.send(event)
            except Exception:  # noqa: BLE001 - isolate exporter failures
                self.drops += 1

    def close(self):
        self.stop.set()
        self.worker.join(timeout=1)

    def trace(self, kind, name):
        def wrap(fn):
            if inspect.iscoroutinefunction(fn):

                @functools.wraps(fn)
                async def invoke(*args, **kwargs):
                    with self.span(kind, name):
                        return await fn(*args, **kwargs)

                return invoke
            return self.span(kind, name)(fn)

        return wrap

    @contextmanager
    def span(self, kind, name):
        parent = self.parent.get()
        uid = str(uuid4())
        start = time.monotonic_ns()
        trace, root = (parent[0], parent[1]) if parent else (uid, start)
        token = self.parent.set((trace, root, uid))
        status = "success"
        try:
            yield uid
        except BaseException as e:
            status = (
                "timeout"
                if isinstance(e, TimeoutError)
                else "canceled"
                if isinstance(e, asyncio.CancelledError)
                else "error"
            )
            raise
        finally:
            self.parent.reset(token)
            try:
                self.queue.put_nowait(
                    {
                        "trace": trace,
                        "id": uid,
                        "parent": parent[2] if parent else None,
                        "offset_ms": (start - root) // 1000000,
                        "duration_ms": (time.monotonic_ns() - start) // 1000000,
                        "name": name
                        if name in ("support", "order", "policy", "refund", "model")
                        else "other",
                        "kind": kind
                        if kind
                        in ("workflow", "tool", "retrieval", "agent", "llm", "graph")
                        else "tool",
                        "status": status,
                    }
                )
            except queue.Full:
                self.drops += 1
