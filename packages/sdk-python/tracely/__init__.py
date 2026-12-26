import asyncio
import contextvars
import functools
import inspect
import os
import queue
import random
import re
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx

from .redact import sanitize


class Monitor:
    def __init__(self, url, key, capacity=512):
        self.pid = os.getpid()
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

    def headers(self):
        parent = self.parent.get()
        if not parent:
            return {}
        trace, _, span, root_start = parent
        return {
            "traceparent": f"00-{UUID(trace).hex}-{UUID(span).hex[-16:]}-01",
            "tracely-root-start": root_start,
            "tracely-parent": span,
        }

    @contextmanager
    def continue_trace(self, headers):
        # Call only at a trusted service boundary.
        parent = None
        try:
            version, trace, span, flags = headers["traceparent"].split("-")
            root_start = headers["tracely-root-start"]
            started = datetime.fromisoformat(root_start)
            full = UUID(headers.get("tracely-parent", span.zfill(32)))
            if (
                version == "00"
                and len(trace) == 32
                and UUID(trace).int
                and len(span) == 16
                and int(span, 16)
                and full.hex.endswith(span)
                and len(flags) == 2
                and started.tzinfo
            ):
                elapsed = (datetime.now(UTC) - started).total_seconds()
                if -300 <= elapsed <= 86400:
                    parent = (
                        str(UUID(trace)),
                        time.monotonic_ns() - int(max(elapsed, 0) * 1e9),
                        str(full),
                        root_start,
                    )
        except (KeyError, ValueError, TypeError, AttributeError):
            pass
        token = self.parent.set(parent)
        try:
            yield
        finally:
            self.parent.reset(token)

    @contextmanager
    def span(
        self,
        kind,
        name,
        *,
        usage=None,
        approved_content=None,
        attempt=1,
        invocation_id=None,
        links=(),
        first_token_ms=None,
        prompt_snapshot=None,
        tags=(),
        release_sha=None,
    ):
        if self.pid != os.getpid():
            self.__init__(self.url, self.key, self.queue.maxsize)
        parent = self.parent.get()
        uid = str(uuid4())
        start = time.monotonic_ns()
        trace, root = (parent[0], parent[1]) if parent else (uid, start)
        root_start = parent[3] if parent else datetime.now(UTC).isoformat()
        token = self.parent.set((trace, root, uid, root_start))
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
                if self.stop.is_set():
                    raise queue.Full
                clean = None
                if usage is not None:
                    clean = {
                        k: usage[k]
                        for k in ("input_tokens", "cached_tokens", "output_tokens")
                        if type(usage.get(k)) is int and usage[k] >= 0
                    }
                    clean["model"] = (
                        usage["model"]
                        if usage.get("model")
                        in (
                            "fixture",
                            "gpt-4o",
                            "gpt-4o-mini",
                            "gpt-4.1",
                            "gpt-4.1-mini",
                        )
                        else "unknown"
                    )
                    clean["cached_in_input"] = usage.get("cached_in_input") is not False
                self.queue.put_nowait(
                    {
                        "trace": trace,
                        "tags": [
                            tag
                            for tag in tags
                            if tag
                            in (
                                "refund",
                                "support",
                                "checkout",
                                "billing",
                                "search",
                                "test",
                            )
                        ][:6],
                        "root_start": root_start,
                        "usage": clean,
                        "prompt_snapshot": prompt_snapshot
                        if isinstance(prompt_snapshot, str)
                        and re.fullmatch("[0-9a-f]{64}", prompt_snapshot)
                        else None,
                        "release_sha": release_sha
                        if isinstance(release_sha, str)
                        and re.fullmatch("[0-9a-f]{40}", release_sha)
                        else None,
                        "content": sanitize(approved_content) or None,
                        "attempt": attempt if type(attempt) is int else 1,
                        "invocation_id": str(UUID(str(invocation_id)))
                        if invocation_id
                        else None,
                        "links": [str(UUID(str(link))) for link in links][:32],
                        "first_token_ms": first_token_ms
                        if type(first_token_ms) is int
                        else None,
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
            except Exception:  # noqa: BLE001 - instrumentation cannot replace a customer exception
                self.drops += 1
