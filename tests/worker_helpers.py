import time

from apps.api.access import scoped
from apps.worker.__main__ import process


def drain(project):
    """Allow the Compose worker to finish jobs it claimed during this test."""
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if process(project):
            continue
        with scoped(project) as db:
            pending = db.execute(
                "select 1 from jobs where body is not null and attempts < 5 limit 1"
            ).fetchone()
        if not pending:
            return
        time.sleep(0.05)
    raise AssertionError("inbox did not drain")
