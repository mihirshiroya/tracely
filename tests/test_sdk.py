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
