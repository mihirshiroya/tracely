import pytest
from tracely import Monitor

from examples.support import run


@pytest.mark.parametrize("mode", ["custom", "langchain", "langgraph"])
def test_agents(mode, monkeypatch):
    events: list[dict] = []
    monitor = Monitor("", "")
    monkeypatch.setattr(monitor, "send", events.append)
    assert run(mode, monitor)["supported"] is False
    monitor.close()
    assert [e["status"] for e in events] == ["success", "timeout", "success", "success"]
    assert all(e["parent"] == events[-1]["id"] for e in events[:-1])


def test_framework_callbacks(monkeypatch):
    from langchain_core.runnables import RunnableLambda
    from langgraph.graph import StateGraph
    from tracely.frameworks import TraceHandler

    events: list[dict] = []
    m = Monitor("", "")
    monkeypatch.setattr(m, "send", events.append)
    handler = TraceHandler(m)
    graph = StateGraph(dict)
    graph.add_node("answer", RunnableLambda(lambda s: s))
    graph.set_entry_point("answer")
    graph.set_finish_point("answer")
    graph.compile().invoke({"secret": "canary"}, config={"callbacks": [handler]})
    m.close()
    assert len(events) >= 2 and "canary" not in str(events)
    assert len({e["id"] for e in events}) == len(events)
    assert len({e["trace"] for e in events}) == 1
    assert any(e["kind"] == "graph" for e in events)


def test_shared_callbacks_retries_loops_and_links(monkeypatch):
    from uuid import uuid4

    from tracely.frameworks import TraceHandler

    from apps.api.ingest import Span

    events: list[dict] = []
    monitor = Monitor("", "project-secret")
    monkeypatch.setattr(monitor, "send", events.append)
    first, second = TraceHandler(monitor), TraceHandler(monitor)
    root, left, retry, right, join, loop = [uuid4() for _ in range(6)]
    first.on_chain_start({}, {}, run_id=root)
    for run_id, node, step in [
        (left, "left", 1),
        (retry, "left", 1),
        (right, "right", 1),
        (join, "join", 2),
        (loop, "left", 3),
    ]:
        metadata = {
            "langgraph_node": node,
            "thread_id": "private-thread",
            "checkpoint_id": "private-checkpoint",
            "langgraph_step": step,
        }
        if run_id == join:
            metadata["tracely_links"] = [retry, right, right, "private-invalid"]
        for handler in first, second:
            handler.on_chain_start(
                {}, {}, run_id=run_id, parent_run_id=root, metadata=metadata
            )
        if run_id == left:
            second.on_chain_error(TimeoutError(), run_id=run_id)
        first.on_chain_end({}, run_id=run_id)
        second.on_chain_end({}, run_id=run_id)
    second.on_chain_end({}, run_id=root)
    monitor.close()
    assert (
        len(events) == 6
        and "private" not in str(events)
        and "_groups" not in str(events)
    )
    spans = [Span.model_validate(e) for e in events]
    assert [s.attempt for s in spans] == [1, 2, 1, 1, 1, 1]
    assert spans[0].invocation_id == spans[1].invocation_id != spans[4].invocation_id
    assert spans[3].links == [retry, right]
    assert spans[0].status == "timeout"
    assert spans[0].thread_ref and spans[0].thread_ref == spans[3].thread_ref
    assert (
        spans[0].checkpoint_ref and spans[0].checkpoint_ref == spans[4].checkpoint_ref
    )
    assert "node_ref" not in spans[-1].model_dump()


def test_parallel_node_calls_are_independent(monkeypatch):
    from uuid import uuid4

    from tracely.frameworks import TraceHandler

    events: list[dict] = []
    monitor = Monitor("", "")
    monkeypatch.setattr(monitor, "send", events.append)
    handler = TraceHandler(monitor)
    root, left, right = uuid4(), uuid4(), uuid4()
    handler.on_chain_start({}, {}, run_id=root)
    for child in left, right:
        handler.on_chain_start(
            {},
            {},
            run_id=child,
            parent_run_id=root,
            metadata={"langgraph_node": "map", "langgraph_step": 1},
        )
    for child in left, right, root:
        handler.on_chain_end({}, run_id=child)
    monitor.close()
    assert events[0]["invocation_id"] != events[1]["invocation_id"]
    assert events[0]["attempt"] == events[1]["attempt"] == 1
    assert "_retry" not in str(events)
