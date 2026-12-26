from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api.access import authorize, scoped
from apps.api.accounting import observations as minute_rows
from packages.domain.metrics import (
    cost,
    invocation_summary,
    prices_at,
    rate_history,
    reconcile,
    summarize,
)

router = APIRouter()


class Filters(BaseModel):
    workflow: str | None = Field(None, max_length=64)
    version: str | None = Field(None, pattern="^[a-f0-9]{1,40}$")
    model: str | None = Field(None, max_length=64)
    tool: str | None = Field(None, max_length=64)
    tag: str | None = Field(None, max_length=64)
    status: (
        Literal["running", "success", "error", "incomplete", "canceled", "timeout"]
        | None
    ) = None
    latency: int | None = Field(None, ge=0, le=86400000)
    minimum_usd: Decimal | None = Field(None, ge=0, max_digits=24, decimal_places=12)
    trace_id: UUID | None = None
    thread_ref: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    score_below: float | None = Field(None, ge=0, le=1)
    start: datetime | None = None
    end: datetime | None = None
    before: datetime | None = None
    cursor: UUID | None = None
    limit: int = Field(100, ge=1, le=500)


def traces(
    project, start, end, target=None, limit=None, before=None, cursor=None, filters=None
):
    first = before is None
    before = before or end
    cursor = cursor or UUID(int=0)
    with scoped(project) as db:
        env = environment(db)
        result = []
        if project == "demo" and first and not target and not filters:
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
        with filter as (select %s::jsonb as f), roots as (
          select r.trace,r.started,s.data from trace_registry r join spans s using(project_id,trace) cross join filter
          where s.id=r.trace and r.started>=%s and r.started<%s and (%s::uuid is null or r.trace=%s)
          and (r.started,r.trace)<(%s,%s)
          and (not f ? 'workflow' or s.data->>'name'=f->>'workflow')
          and (not f ? 'status' or s.data->>'status'=f->>'status')
          and (not f ? 'latency' or (s.data->>'duration_ms')::bigint>=(f->>'latency')::bigint)
          and (not f ? 'version' or exists(select 1 from spans t where t.trace=r.trace and starts_with(t.data->>'release_sha',f->>'version')))
          and (not f ? 'model' or exists(select 1 from spans t where t.trace=r.trace and t.data->'usage'->>'model'=f->>'model'))
          and (not f ? 'tool' or exists(select 1 from spans t where t.trace=r.trace and t.data->>'kind'='tool' and t.data->>'name'=f->>'tool'))
          and (not f ? 'tag' or exists(select 1 from spans t where t.trace=r.trace and t.data->'tags' ? (f->>'tag')))
          and (not f ? 'thread_ref' or exists(select 1 from spans t where t.trace=r.trace and t.data->>'thread_ref'=f->>'thread_ref'))
          and (not f ? 'score_below' or exists(select 1 from assessments a join payloads p using(project_id,trace,span,revision)
            where a.trace=r.trace and p.expires>now() and (a.result->>'score')::numeric<(f->>'score_below')::numeric))
          order by r.started desc,r.trace desc limit %s
        )
        select r.data,jsonb_agg(s.data order by (s.data->>'offset_ms')::bigint,s.id)
        filter(where s.id<>r.trace),r.started from roots r join spans s using(trace)
        group by r.trace,r.data,r.started order by r.started desc,r.trace desc""",
            (Jsonb(filters or {}), start, end, target, target, before, cursor, limit),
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
def listing(project: str, request: Request, query: Annotated[Filters, Query()]):
    authorize(
        request, project, "reviewer" if query.score_below is not None else "viewer"
    )
    before, cursor = query.before, query.cursor
    if bool(before) != bool(cursor) or (before and not before.tzinfo):
        raise HTTPException(422)
    filters = query.model_dump(
        mode="json",
        exclude_none=True,
        exclude={"start", "end", "limit", "cursor", "before", "trace_id"},
    )
    bounds = window(query.start, query.end)
    results: list[dict] = []
    while True:
        batch = traces(
            project,
            *bounds,
            target=query.trace_id,
            before=before,
            cursor=cursor,
            limit=query.limit,
            filters=filters,
        )
        if query.minimum_usd is None:
            return batch
        results.extend(
            t
            for t in batch
            if t["usd"] is not None and Decimal(t["usd"]) >= query.minimum_usd
        )
        if len(batch) < query.limit or len(results) >= query.limit:
            return results[: query.limit]
        before, cursor = batch[-1]["started"], UUID(batch[-1]["id"])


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
        for s in [root, *root["spans"]]:
            if s.get("kind") == kind:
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
            **invocation_summary(rows),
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
