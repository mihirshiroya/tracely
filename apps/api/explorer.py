from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from apps.api.access import authorize, scoped
from apps.api.accounting import observations as minute_rows
from packages.domain.metrics import cost, prices_at, rate_history, reconcile, summarize

router = APIRouter()


def traces(project, start, end, target=None, limit=None, before=None, cursor=None):
    first = before is None
    before = before or end
    cursor = cursor or UUID(int=0)
    with scoped(project) as db:
        env = environment(db)
        result = []
        if project == "demo" and first and not target:
            data = db.execute(
                "select payload from demo where name='refund'"
            ).fetchone()[0]
            result.append(
                {
                    "id": "refund",
                    "name": "Refund request",
                    "status": "success",
                    "duration_ms": 510,
                    "traffic": "demo",
                    "usd": str(cost(**data["usage"])),
                    "spans": [
                        {
                            "name": s["name"],
                            "kind": "tool" if s["name"] == "order" else "retrieval",
                            "offset_ms": s["start"],
                            "duration_ms": s["end"] - s["start"],
                            "status": s["status"],
                        }
                        for s in data["spans"]
                    ],
                }
            )
        cards = rate_history(db)
        for root, children, started in db.execute(
            """
        with roots as (
          select r.trace,r.started,s.data from trace_registry r join spans s using(project_id,trace)
          where s.id=r.trace and r.started>=%s and r.started<%s and (%s::uuid is null or r.trace=%s)
          and (r.started,r.trace)<(%s,%s)
          order by r.started desc,r.trace desc limit %s
        )
        select r.data,jsonb_agg(s.data order by (s.data->>'offset_ms')::bigint,s.id)
        filter(where s.id<>r.trace),r.started from roots r join spans s using(trace)
        group by r.trace,r.data,r.started order by r.started desc,r.trace desc""",
            (start, end, target, target, before, cursor, limit),
        ):
            prices = prices_at(cards, started)
            result.append(
                reconcile(
                    {
                        **root,
                        "traffic": env,
                        "started": started,
                        "spans": children or [],
                    },
                    prices,
                )
            )
        return result


def window(start, end) -> tuple[datetime, datetime]:
    end = end or datetime.now(UTC) + timedelta(minutes=5)
    start = start or end - timedelta(days=1)
    if (
        not start.tzinfo
        or not end.tzinfo
        or not timedelta(0) < end - start <= timedelta(days=31)
    ):
        raise HTTPException(422)
    return start, end


@router.get("/v1/projects/{project}/traces")
def listing(
    project: str,
    request: Request,
    start: datetime | None = None,
    end: datetime | None = None,
    before: datetime | None = None,
    cursor: UUID | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    authorize(request, project)
    if bool(before) != bool(cursor) or (before and not before.tzinfo):
        raise HTTPException(422)
    return traces(
        project, *window(start, end), before=before, cursor=cursor, limit=limit
    )


@router.get("/v1/projects/{project}/traces/{uid}")
def detail(project: str, uid: str, request: Request):
    authorize(request, project)
    try:
        target = UUID(uid) if uid != "refund" else None
    except ValueError:
        raise HTTPException(404)
    for t in traces(
        project,
        *window(datetime.now(UTC) - timedelta(days=30), None),
        target=target,
        limit=1,
    ):
        if t["id"] == uid:
            return t
    raise HTTPException(404)


@router.get("/v1/projects/{project}/metrics")
def metrics(
    project: str,
    request: Request,
    start: datetime | None = None,
    end: datetime | None = None,
):
    authorize(request, project)
    start, end = window(start, end)
    rows = traces(project, start, end, limit=0) if project == "demo" else []
    with scoped(project) as db:
        env = environment(db)
        all_rows = minute_rows(db, start - (end - start), end)
    for row in all_rows:
        row["traffic"] = env
    rows.extend(r for r in all_rows if r["started"] >= start)
    previous = [r for r in all_rows if r["started"] < start]
    series = []
    for i in range(12):
        left = start + (end - start) * i / 12
        right = start + (end - start) * (i + 1) / 12
        observations = [
            r for r in rows if r["traffic"] == env and left <= r["started"] < right
        ]
        series.append({"start": left, "end": right, **summarize(observations)})
    return {
        scope: {
            "series": series if scope == env else [],
            **summarize([r for r in rows if r["traffic"] == scope]),
            "previous": summarize([r for r in previous if r["traffic"] == scope])
            if scope != "demo"
            else None,
        }
        for scope in ("demo", env)
    }


@router.get("/v1/projects/{project}/tools")
@router.get("/v1/projects/{project}/models")
def breakdown(
    project: str,
    request: Request,
    start: datetime | None = None,
    end: datetime | None = None,
):
    authorize(request, project)
    kind = "tool" if request.url.path.endswith("/tools") else "llm"
    groups: dict[tuple[str, str], list[dict]] = {}
    for root in traces(project, *window(start, end)):
        for s in root["spans"]:
            if s["kind"] == kind:
                name = (s.get("usage") or {}).get("model", s["name"])
                groups.setdefault((root["traffic"], name), []).append(
                    {
                        **s,
                        "spans": [],
                        "usd": s.get("attempt_usd"),
                        "status": "error" if s["status"] == "timeout" else s["status"],
                    }
                )
    return [
        {
            "traffic": scope,
            "name": name,
            "retries": sum(r.get("attempt", 1) > 1 for r in rows),
            **summarize(rows),
        }
        for (scope, name), rows in groups.items()
    ]


@router.get("/v1/projects/{project}/incidents")
def incidents(project: str, request: Request):
    authorize(request, project)
    with scoped(project) as db:
        return db.execute(
            "select observed,signal||' '||state from incidents order by observed desc limit 50"
        ).fetchall()


@router.get("/v1/projects/{project}/export")
def export(project: str, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        db.execute("insert into audit(actor,action) values(%s,'export')", (actor,))
        return [row[0] for row in db.execute("select data from spans")]


@router.delete("/v1/projects/{project}/traces/{uid}")
def delete(project: str, uid: UUID, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(7,hashtext(%s))", (project,))
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (str(uid),))
        if not db.execute(
            "delete from spans where trace=%s returning id", (uid,)
        ).fetchone():
            raise HTTPException(404)
        db.execute("delete from payloads where trace=%s", (uid,))
        db.execute("insert into deletions(trace) values(%s)", (uid,))
        db.execute("insert into audit(actor,action) values(%s,'delete')", (actor,))


def environment(db):
    return db.execute(
        "select environment from projects where id=current_setting('app.project')"
    ).fetchone()[0]
