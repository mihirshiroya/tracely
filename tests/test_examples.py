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
