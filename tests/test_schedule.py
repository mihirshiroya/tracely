from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.api.access import scoped
from tests.test_access import login


def test_schedule():
    from apps.worker.schedule import due

    c = login()
    p = "schedule-" + uuid4().hex
    c.post("/v1/projects/demo/projects", json={"name": p}).raise_for_status()
    path = "/v1/projects/" + p
    c.post(
        path + "/invitations", json={"subject": "dev-engineer", "role": "engineer"}
    ).raise_for_status()
    engineer = login("engineer")
    engineer.post("/v1/invitations/" + p).raise_for_status()
    base = path + "/schedules"
    content = "external_id,input,expected\n" + "\n".join(
        f"{i},order-{i},defer" for i in range(120)
    )
    sid = c.post(
        path + "/imports",
        json={"format": "csv", "content": content, "consent": True, "publish": True},
    ).json()["id"]
    start = datetime.now(UTC) + timedelta(hours=1)
    config = {
        "snapshot": sid,
        "baseline": "a" * 40,
        "candidate": "b" * 40,
        "repetitions": 1,
        "max_per_trial": "0.1",
        "budget": "1",
        "start": start.isoformat(),
        "interval_hours": 24,
    }
    assert engineer.post(base, json=config).status_code == 403
    uid = c.post(base, json=config).json()["id"]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: due(p, start), range(2)))
    with scoped(p) as db:
        row = db.execute(
            "select last_run,next_run from schedules where id=%s", (uid,)
        ).fetchone()
        assert row[1] == start + timedelta(days=1)
        assert db.execute(
            "select count(*) from trials where experiment=%s", (row[0],)
        ).fetchone() == (240,)
        assert db.execute(
            "select count(*) from experiments where manifest->>'schedule'=%s", (uid,)
        ).fetchone() == (1,)
    key = c.post(path + "/keys?scope=runner").json()["key"]
    assert c.get(
        "/v1/runner/pending", headers={"Authorization": "Bearer " + key}
    ).json() == [str(row[0])]
    assert c.get("/v1/runner/pending").status_code == 401
    assert c.delete(base + "/" + uid).is_success
    due(p, start + timedelta(days=2))
    assert not any(s["id"] == uid for s in c.get(base).json())
