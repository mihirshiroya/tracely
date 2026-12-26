"""Optional LangChain and LangGraph callbacks. Inputs and outputs are never retained."""

import time
from datetime import UTC, datetime
from queue import Full
from threading import RLock

from langchain_core.callbacks import BaseCallbackHandler


class TraceHandler(BaseCallbackHandler):
    run_inline = True
    raise_error = False

    def __init__(self, monitor):
        self.monitor = monitor
        self.active: dict = {}
        self.finished: dict = {}
        self.lock = RLock()

    def _start(self, kind, run_id, parent_run_id, metadata):
        with self.lock:
            if run_id in self.active or run_id in self.finished:
                return
            if len(self.active) >= self.monitor.queue.maxsize:
                self.monitor.drops += 1
                return
            now = time.monotonic_ns()
            parent = self.active.get(parent_run_id)
            if kind == "workflow" and (metadata or {}).get("langgraph_node"):
                kind = "graph"
            self.active[run_id] = {
                "trace": parent["trace"] if parent else str(run_id),
                "parent": str(parent_run_id) if parent else None,
                "id": str(run_id),
                "kind": kind,
                "name": "model" if kind == "llm" else "other",
                "root_start": parent["root_start"]
                if parent
                else datetime.now(UTC).isoformat(),
                "offset_ms": parent["offset_ms"] + (now - parent["start"]) // 1000000
                if parent
                else 0,
                "start": now,
            }

    def on_chain_start(
        self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kwargs
    ):
        self._start("workflow", run_id, parent_run_id, metadata)

    def on_tool_start(
        self, serialized, input_str, *, run_id, parent_run_id=None, **kwargs
    ):
        self._start("tool", run_id, parent_run_id, None)

    def on_retriever_start(
        self, serialized, query, *, run_id, parent_run_id=None, **kwargs
    ):
        self._start("retrieval", run_id, parent_run_id, None)

    def on_llm_start(
        self, serialized, prompts, *, run_id, parent_run_id=None, **kwargs
    ):
        self._start("llm", run_id, parent_run_id, None)

    def on_chat_model_start(
        self, serialized, messages, *, run_id, parent_run_id=None, **kwargs
    ):
        self._start("llm", run_id, parent_run_id, None)

    def on_llm_new_token(self, token, *, run_id, **kwargs):
        with self.lock:
            if token and run_id in self.active:
                item = self.active[run_id]
                item.setdefault(
                    "first_token_ms", (time.monotonic_ns() - item["start"]) // 1000000
                )

    def _end(self, run_id, status, usage=None):
        with self.lock:
            item = self.active.pop(run_id, None)
            if not item:
                return
            self.finished[run_id] = True
            if len(self.finished) > 4096:
                self.finished.pop(next(iter(self.finished)))
            item["duration_ms"] = (time.monotonic_ns() - item.pop("start")) // 1000000
            item["status"] = status
            if usage and all(
                type(usage.get(k)) is int for k in ("input_tokens", "output_tokens")
            ):
                cached = (usage.get("input_token_details") or {}).get("cache_read")
                if type(cached) is int:
                    item["usage"] = {
                        "input_tokens": usage["input_tokens"],
                        "output_tokens": usage["output_tokens"],
                        "cached_tokens": cached,
                    }
            try:
                self.monitor.queue.put_nowait(item)
            except Full:
                self.monitor.drops += 1

    def on_llm_end(self, response, *, run_id, **kwargs):
        generations = getattr(response, "generations", None)
        message = (
            getattr(generations[0][0], "message", None)
            if generations and generations[0]
            else None
        )
        self._end(run_id, "success", getattr(message, "usage_metadata", None))

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        self._end(run_id, "success")

    def on_chain_error(self, error, *, run_id, **kwargs):
        self._end(run_id, "timeout" if isinstance(error, TimeoutError) else "error")

    def on_retriever_end(self, documents, *, run_id, **kwargs):
        self._end(run_id, "success")

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._end(run_id, "success")

    on_retriever_error = on_tool_error = on_llm_error = on_chain_error
