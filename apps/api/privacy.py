import json
import os
from decimal import Decimal
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from apps.api.access import authorize, scoped

router = APIRouter(prefix="/v1/projects/{project}")


class Settings(BaseModel):
    stale_minutes: int = Field(default=60, ge=1, le=43200)
    backlog_seconds: int = Field(default=300, ge=1, le=86400)
    cooldown_minutes: int = Field(default=5, ge=0, le=1440)
    daily_usd: Decimal | None = Field(
        default=None, gt=0, max_digits=24, decimal_places=12
    )
    calls_per_minute: int | None = Field(default=None, gt=0, le=100000)
    concurrent_calls: int | None = Field(default=None, gt=0, le=10000)
    latency_ms: int | None = Field(default=None, gt=0, le=86400000)
    tool_error_percent: int | None = Field(default=None, ge=0, le=100)
    cost_usd: Decimal | None = Field(
        default=None, gt=0, max_digits=24, decimal_places=12
    )
    capture: bool = False
    judging: bool = False
    content_days: int = Field(default=7, ge=1, le=7)
    metadata_days: int = Field(default=30, ge=1, le=30)
    quota: int = Field(default=300, ge=1, le=3000)
    sample_percent: int = Field(default=0, ge=0, le=100)
    error_percent: int = Field(default=5, ge=0, le=100)
    min_requests: int = Field(default=50, ge=1, le=100000)

    @model_validator(mode="after")
    def check(self):
        if self.content_days > self.metadata_days or self.judging and not self.capture:
            raise ValueError("invalid consent or retention")
        return self


def settings(db):
    row = db.execute("select to_jsonb(s) from settings s").fetchone()
    return Settings.model_validate(row[0]) if row else Settings()


@router.get("/settings")
def read(project: str, request: Request) -> Settings:
    authorize(request, project, "admin")
    with scoped(project) as db:
        return settings(db)


@router.put("/settings")
def save(project: str, request: Request, data: Settings) -> Settings:
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (project,))
        db.execute("delete from settings")
        db.execute(
            """insert into settings(stale_minutes,backlog_seconds,cooldown_minutes,daily_usd,calls_per_minute,concurrent_calls,capture,judging,content_days,metadata_days,quota,sample_percent,error_percent,min_requests,latency_ms,tool_error_percent,cost_usd)
        values(%(stale_minutes)s,%(backlog_seconds)s,%(cooldown_minutes)s,%(daily_usd)s,%(calls_per_minute)s,%(concurrent_calls)s,%(capture)s,%(judging)s,%(content_days)s,%(metadata_days)s,%(quota)s,%(sample_percent)s,%(error_percent)s,%(min_requests)s,%(latency_ms)s,%(tool_error_percent)s,%(cost_usd)s)""",
            data.model_dump(),
        )
        if not data.capture:
            db.execute("delete from payloads")
        else:
            db.execute(
                "update payloads set expires=least(expires, now()+%s*interval '1 day')",
                (data.content_days,),
            )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "settings " + data.model_dump_json()),
        )
    return data


def cipher():
    return AESGCM(bytes.fromhex(os.environ["CONTENT_KEY"]))


def store_payloads(db, project, payloads, days):
    encryption = cipher()
    params = []
    for span, content in payloads:
        aad = f"{project}/{span.trace}/{span.id}/{span.revision}".encode()
        nonce = os.urandom(12)
        encrypted = nonce + encryption.encrypt(nonce, json.dumps(content).encode(), aad)
        params.append((span.trace, span.id, span.revision, encrypted, days))
    with db.cursor() as cur:
        cur.executemany(
            """insert into payloads(trace,span,revision,ciphertext,expires) values(%s,%s,%s,%s,now()+%s*interval '1 day')
        on conflict(project_id,trace,span) do update set ciphertext=excluded.ciphertext,revision=excluded.revision,expires=excluded.expires
        where payloads.revision<excluded.revision""",
            params,
        )


@router.get("/spans/{span}/payload")
def payload(project: str, span: UUID, trace: UUID, request: Request):
    actor = authorize(request, project, "reviewer")
    with scoped(project) as db:
        row = db.execute(
            """select p.ciphertext,p.revision from payloads p join spans s on
        (s.trace,s.id,s.revision)=(p.trace,p.span,p.revision) where p.trace=%s and p.span=%s and p.expires>now()""",
            (trace, span),
        ).fetchone()
        if not row or not settings(db).capture:
            raise HTTPException(404)
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"read payload {trace}/{span}"),
        )
        blob, revision = row
        return json.loads(
            cipher().decrypt(
                blob[:12], blob[12:], f"{project}/{trace}/{span}/{revision}".encode()
            )
        )


def sample(db, project):
    from psycopg.types.json import Jsonb

    from packages.domain.judge import advisory

    policy = settings(db)
    if not policy.capture or not policy.judging:
        return
    rows = db.execute(
        """select p.trace,p.span,p.revision,p.ciphertext from payloads p
    join spans s on s.trace=p.trace and s.id=p.span and s.revision=p.revision
    join spans root on root.trace=s.trace and root.id=s.trace
    left join assessments a on a.trace=s.trace and a.span=s.id and a.revision=s.revision
    where a.trace is null and p.expires>now() and root.data->>'status' in ('success','error')
    and greatest(root.updated_at,s.updated_at)<=now()-interval '30 seconds' and mod(abs(hashtext(p.trace::text)::bigint),100)<%s
    limit 25 for update of p skip locked""",
        (policy.sample_percent,),
    ).fetchall()
    for trace, span, revision, blob in rows:
        content = json.loads(
            cipher().decrypt(
                blob[:12], blob[12:], f"{project}/{trace}/{span}/{revision}".encode()
            )
        )
        result = advisory(content)
        db.execute(
            """insert into assessments(trace,span,revision,rubric,result)
            values(%s,%s,%s,'literal-v1',%s) on conflict(project_id,trace,span)
            do update set revision=excluded.revision,result=excluded.result,created=now()""",
            (trace, span, revision, Jsonb(result)),
        )


@router.get("/sampling")
def stats(project: str, request: Request):
    from packages.domain.judge import calibration

    authorize(request, project, "reviewer")
    with scoped(project) as db:
        enabled = settings(db).judging
        eligible, sampled, scored = (
            db.execute("""select count(*),count(a.span),count(a.result->'score')
        from payloads p join spans s on s.trace=p.trace and s.id=p.span and s.revision=p.revision join spans root on root.trace=p.trace and root.id=p.trace
        left join assessments a on p.trace=a.trace and p.span=a.span and a.revision=p.revision
        where p.expires>now() and root.data->>'status' in ('success','error') and greatest(root.updated_at,s.updated_at)<=now()-interval '30 seconds'""").fetchone()
        )
        decisions = db.execute("""select (a.result->>'unsupported')::int>0,d.decision from assessments a
            join adjudications d using(project_id,trace,span,revision)
            join payloads p using(project_id,trace,span,revision) where p.expires>now() and a.result ? 'score'""").fetchall()
    return {
        "enabled": enabled,
        "eligible": eligible,
        "sampled": sampled,
        "scored": scored,
        "skipped": eligible - sampled,
        "calibration": calibration(decisions),
    }


@router.get("/reviews")
def queue(project: str, request: Request):
    actor = authorize(request, project, "reviewer")
    with scoped(project) as db:
        return db.execute(
            """select a.trace,a.span,a.revision from assessments a
         join payloads p using(project_id,trace,span,revision) where p.expires>now() and a.result ? 'score'
         and not exists(select 1 from adjudications d where d.trace=a.trace and d.span=a.span and d.revision=a.revision and (d.actor=%s or d.decision='confirm'))
         and (select count(*) from adjudications d where d.trace=a.trace and d.span=a.span and d.revision=a.revision and d.decision='overturn')<2
         order by (a.result->>'unsupported')::int desc,a.created limit 50""",
            (actor,),
        ).fetchall()


@router.post("/reviews/{trace}/{span}/{revision}/{decision}")
def decide(
    project: str,
    trace: UUID,
    span: UUID,
    revision: int,
    decision: str,
    request: Request,
):
    actor = authorize(request, project, "reviewer")
    if decision not in {"confirm", "overturn", "abstain", "supported", "unsupported"}:
        raise HTTPException(422)
    with scoped(project) as db:
        row = db.execute(
            """select (a.result->>'unsupported')::int=0 from assessments a
        join payloads p using(project_id,trace,span,revision)
        where a.trace=%s and a.span=%s and a.revision=%s and p.expires>now() and a.result ? 'score'
        for update of a""",
            (trace, span, revision),
        ).fetchone()
        if not row:
            raise HTTPException(409)
        previous = db.execute(
            "select actor,decision from adjudications where trace=%s and span=%s and revision=%s",
            (trace, span, revision),
        ).fetchall()
        decisive = [choice for _, choice in previous if choice != "abstain"]
        if (
            any(subject == actor for subject, _ in previous)
            or "confirm" in decisive
            or len(decisive) >= 2
        ):
            raise HTTPException(409)
        if decision in ("supported", "unsupported"):
            decision = "confirm" if row[0] == (decision == "supported") else "overturn"
        supported = (
            None
            if decision == "abstain"
            else (row[0] if decision == "confirm" else not row[0])
        )
        db.execute(
            """insert into adjudications(trace,span,revision,actor,decision,supported)
        values(%s,%s,%s,%s,%s,%s)""",
            (trace, span, revision, actor, decision, supported),
        )
    return {"decision": decision}


@router.get("/adjudicated")
def adjudicated(project: str, request: Request):
    authorize(request, project, "reviewer")
    with scoped(project) as db:
        rows = db.execute("""select a.trace,a.span,a.revision,a.result->'score',count(d.supported),bool_and(d.supported),bool_or(d.supported),
        bool_or(d.decision='confirm') from assessments a join adjudications d using(project_id,trace,span,revision)
        join payloads p using(project_id,trace,span,revision) where p.expires>now()
        group by a.trace,a.span,a.revision,a.result,a.created having count(d.supported)>=2 or bool_or(d.decision='confirm')
        order by a.created desc limit 100""").fetchall()
        return [
            {
                "trace": trace,
                "span": span,
                "revision": revision,
                "original": score,
                "reviews": count,
                "adjudicated": int(low) if low is not None and low == high else None,
                "disputed": low != high,
            }
            for trace, span, revision, score, count, low, high, _ in rows
        ]


@router.get("/deliveries")
def deliveries(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return [
            r[0]
            for r in db.execute(
                "select to_jsonb(d) from deliveries d order by observed desc limit 100"
            )
        ]


@router.post("/deliveries/test")
def test_delivery(project: str, request: Request):
    from packages.domain.alerts import enqueue

    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        enqueue(db, "test")
        db.execute(
            "insert into audit(actor,action) values(%s,'notification test')", (actor,)
        )
    return {"state": "queued"}


@router.post("/deliveries/{uid}/retry")
def retry(project: str, uid: UUID, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        if not db.execute(
            "update deliveries set attempts=0,status='pending',due=now() where id=%s and status='failed' returning id",
            (uid,),
        ).fetchone():
            raise HTTPException(409)
    return {"state": "queued"}
