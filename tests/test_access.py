import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from apps.api.access import resolve, scoped
from apps.api.main import app


def login(role="admin"):
    c = TestClient(
        app,
        base_url="https://localhost:5173",
        headers={"origin": "https://localhost:5173"},
    )
    assert c.post("/dev/login/" + role).status_code == 200
    return c


def test_keys():
    url = "/v1/projects/demo/keys"
    assert login("viewer").post(url).status_code == 403
    c = login()
    assert c.post(url.replace("demo", "other")).status_code == 404
    key = c.post(url).json()["key"]
    assert resolve(key) == "demo"
    assert c.delete(url + "/" + key.split(".")[0]).is_success
    with pytest.raises(HTTPException):
        resolve(key)


def test_isolation():
    with scoped("demo") as db:
        db.execute(
            "insert into audit(project_id,actor,action) values('demo','test','read')"
        )
    with scoped("other") as db:
        assert not db.execute("select * from audit where actor='test'").fetchall()


def test_control_plane_isolation():
    from apps.api.access import connect

    with connect() as db:
        assert not db.execute("select * from memberships").fetchall()
        assert not db.execute("select * from keys").fetchall()
    with scoped("demo") as db:
        assert len(db.execute("select * from memberships").fetchall()) == 4
    with scoped("other") as db:
        assert not db.execute("select * from memberships").fetchall()
        assert not db.execute("select * from keys").fetchall()


def test_pooled_tenants():
    import asyncio

    from packages.db.session import engine, transaction

    async def check():
        database = engine()
        try:
            for project in ["demo", "other", None, "demo", "other"]:
                async with transaction(database, project) as connection:
                    rows = await connection.exec_driver_sql(
                        "select distinct project_id from memberships"
                    )
                    assert rows.fetchall() == ([("demo",)] if project == "demo" else [])
        finally:
            await database.dispose()

    asyncio.run(check())


def test_platform_telemetry_excludes_values(monkeypatch, caplog):
    import logging

    c = login()
    monkeypatch.setenv("TRACELY_PLATFORM_LOGS", "1")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        c.get("/v1/projects/demo/traces?workflow=synthetic-canary").raise_for_status()
    records = [r.getMessage() for r in caplog.records if r.name == "uvicorn.error"]
    assert any("/v1/projects/{project}/traces" in r for r in records)
    assert "synthetic-canary" not in str(records)
