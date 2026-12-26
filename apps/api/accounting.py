from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field

from apps.api.access import authorize, scoped
from packages.domain.metrics import prices_at, rate_history, reconcile

router = APIRouter(prefix="/v1/projects/{project}")


class Rate(BaseModel):
    model: Literal["fixture", "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"]
    effective: AwareDatetime
    fresh: Decimal = Field(ge=0, max_digits=24, decimal_places=12)
    cached: Decimal = Field(ge=0, max_digits=24, decimal_places=12)
    output: Decimal = Field(ge=0, max_digits=24, decimal_places=12)


@router.get("/rates")
def history(project: str, request: Request):
    authorize(request, project)
    with scoped(project) as db:
        return [
            {
                "model": m,
                "id": i,
                "fresh": str(f),
                "cached": str(c),
                "output": str(o),
                "effective": v.lower,
                "until": v.upper,
            }
            for m, i, f, c, o, v in rate_history(db)
        ]


@router.post("/rates")
def publish_rate(project: str, request: Request, data: Rate):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        row = db.execute(
            """insert into project_rates(model,effective,fresh,cached,output,actor) values(%s,%s,%s,%s,%s,%s)
        on conflict do nothing returning id""",
            (data.model, data.effective, data.fresh, data.cached, data.output, actor),
        ).fetchone()
        if not row:
            raise HTTPException(409)
        db.execute(
            "update minute_metrics set observations=null where bucket>=date_trunc('minute',%s::timestamptz)-interval '1 day'",
            (data.effective,),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "publish rate " + str(row[0])),
        )
        return {"id": row[0]}


@router.post("/metrics/rebuild")
def rebuild(project: str, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        count = db.execute("""insert into minute_metrics(bucket) select distinct date_trunc('minute',started) from trace_registry
        on conflict(project_id,bucket) do update set observations=null""").rowcount
        db.execute(
            "insert into audit(actor,action) values(%s,'rebuild minutes')", (actor,)
        )
        return {"queued": count}


def observations(db, start, end, limit=None):
    # Lock dirty buckets before reading source rows. Concurrent writers mark
    # them dirty again after commit, so a late span cannot be lost.
    # A single snapshot supplies clean buckets. Recheck any dirty ones
    # under lock, so concurrent dashboard requests can reuse a rebuild.
    buckets = {}
    if limit is None:
        buckets = dict(
            db.execute(
                """select bucket,observations from minute_metrics
        where bucket>=date_trunc('minute',%s::timestamptz) and bucket<%s""",
                (start, end),
            ).fetchall()
        )
        pending = [b for b, v in buckets.items() if v is None]
        if pending:
            buckets.update(
                db.execute(
                    """select bucket,observations from minute_metrics
            where bucket=any(%s) order by bucket for update""",
                    (pending,),
                ).fetchall()
            )
    else:
        buckets = dict(
            db.execute(
                """select bucket,observations from minute_metrics where bucket>=date_trunc('minute',%s::timestamptz)
        and bucket<%s and observations is null order by bucket limit %s for update skip locked""",
                (start, end, limit),
            ).fetchall()
        )
    dirty = sorted(b for b, rows in buckets.items() if rows is None)
    if dirty:
        cards = rate_history(db)
        grouped: dict = {b: [] for b in dirty}
        # Rebuild many roots together, avoiding repeated partition scans.
        db.execute("set local enable_nestloop=off")
        for stamp, root, children, failures in db.execute(
            """select r.started,root.data,jsonb_agg(s.data) filter(where s.id<>s.trace and (s.data->>'kind'='llm' or s.data->>'usage' is not null
        or s.data->>'reported_usd' is not null or s.data->>'fee_usd' is not null)),
        count(*) filter(where s.id<>s.trace and s.data->>'kind'='tool' and s.data->>'status' in ('error','timeout'))
        from trace_registry r join spans root on root.trace=r.trace and root.id=r.trace join spans s on s.trace=r.trace
        where r.started>=%s and r.started<%s and date_trunc('minute',r.started)=any(%s)
        group by r.started,r.trace,root.data""",
            (dirty[0], dirty[-1] + timedelta(minutes=1), dirty),
        ):
            row = reconcile({**root, "spans": children or []}, prices_at(cards, stamp))
            grouped[stamp.replace(second=0, microsecond=0)].append(
                {
                    "started": stamp.isoformat(),
                    "status": row["status"],
                    "duration_ms": row.get("duration_ms"),
                    "usd": row["usd"],
                    "tool_failures": failures,
                }
            )
        db.execute("set local enable_nestloop=default")
        buckets.update(grouped)
        with db.cursor() as cur:
            cur.executemany(
                "update minute_metrics set observations=%s where bucket=%s",
                [(Jsonb(rows), b) for b, rows in grouped.items()],
            )
    if limit:
        return []
    return [
        {**row, "traffic": "development", "started": stamp, "spans": []}
        for bucket in buckets.values()
        for row in bucket or []
        if start <= (stamp := datetime.fromisoformat(row["started"])) < end
    ]
