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
