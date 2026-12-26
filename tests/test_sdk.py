import pytest
from tracely import Monitor


def test_sdk():
    records: list[dict] = []
    m = Monitor("http://127.0.0.1:1", "test")
    setattr(m, "send", records.append)  # noqa: B010
    with (
        m.span("workflow", "support"),
        pytest.raises(TimeoutError),
        m.span("tool", "secret canary"),
    ):
        raise TimeoutError("secret canary")
    m.close()
    child, root = records
    assert child["parent"] == root["id"]
    assert child["status"] == "timeout"
    assert "canary" not in str(records)


def test_trusted_context(monkeypatch):
    m = Monitor("", "")
    records: list[dict] = []
    monkeypatch.setattr(m, "send", records.append)
    with m.span("workflow", "support") as root:
        headers = m.headers()
    assert headers["traceparent"].startswith("00-")
    with (
        m.continue_trace(headers),
        m.span(
            "llm",
            "model",
            usage={
                "model": "fixture",
                "input_tokens": 10,
                "cached_tokens": 2,
                "output_tokens": 3,
                "reasoning": "canary",
            },
        ),
    ):
        pass
    m.close()
    assert (
        records[1]["parent"] == root
        and records[1]["root_start"] == records[0]["root_start"]
    )
    assert "canary" not in str(records)


def test_resolved_prompt_revision(monkeypatch):
    monitor = Monitor("", "")
    records: list[dict] = []
    monkeypatch.setattr(monitor, "send", records.append)
    with monitor.span("llm", "model", prompt_snapshot="a" * 64, release_sha="b" * 40):
        pass
    monitor.close()
    assert (
        records[0]["prompt_snapshot"] == "a" * 64
        and records[0]["release_sha"] == "b" * 40
    )
