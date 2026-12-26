import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, model_validator
from tracely.redact import sanitize

from apps.api.access import resolve, scoped
from apps.api.privacy import settings, store_payloads

router = APIRouter()


class Usage(BaseModel):
    model: Literal[
        "fixture", "unknown", "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"
    ] = "unknown"
    input_tokens: int = Field(ge=0, le=10**12)
    cached_tokens: int = Field(ge=0, le=10**12)
    output_tokens: int = Field(ge=0, le=10**12)
    cached_in_input: bool = True

    @model_validator(mode="after")
    def validate_cache(self):
        if self.cached_in_input and self.cached_tokens > self.input_tokens:
            raise ValueError("invalid cached usage")
        return self


class Span(BaseModel):
    content: dict[str, str] | None = None
    tags: list[
        Literal["refund", "support", "checkout", "billing", "search", "test"]
    ] = Field(default_factory=list, max_length=6, exclude_if=lambda values: not values)
    root_start: AwareDatetime | None = None
    invocation_id: UUID | None = None
    node_ref: str | None = Field(
        default=None, pattern="^[a-f0-9]{32}$", exclude_if=lambda value: value is None
    )
    thread_ref: str | None = Field(
        default=None, pattern="^[a-f0-9]{32}$", exclude_if=lambda value: value is None
    )
    checkpoint_ref: str | None = Field(
        default=None, pattern="^[a-f0-9]{32}$", exclude_if=lambda value: value is None
    )
    graph_step: int | None = Field(
        default=None, ge=0, lt=2**31, exclude_if=lambda value: value is None
    )
    links: list[UUID] = Field(default_factory=list, max_length=32)
    first_token_ms: int | None = Field(default=None, ge=0, le=86400000)
    prompt_snapshot: str | None = Field(
        default=None, pattern="^[a-f0-9]{64}$", exclude_if=lambda value: value is None
    )
    release_sha: str | None = Field(default=None, pattern="^[a-f0-9]{40}$")
    usage: Usage | None = None
    reported_usd: Decimal | None = Field(
        default=None, ge=0, max_digits=24, decimal_places=12
    )
    fee_usd: Decimal | None = Field(
        default=None, ge=0, max_digits=24, decimal_places=12
    )
    id: UUID
    trace: UUID
    parent: UUID | None = None
    kind: Literal["workflow", "agent", "graph", "tool", "retrieval", "llm"]
    name: Literal["support", "order", "policy", "refund", "model", "other"] = "other"
    status: Literal["success", "error", "running", "canceled", "incomplete", "timeout"]
    duration_ms: int | None = Field(default=None, ge=0)
    offset_ms: int = Field(default=0, ge=0, le=86400000)
    revision: int = Field(default=1, gt=0, lt=2147483648)
    attempt: int = Field(default=1, gt=0)
    schema_version: Literal[1] = 1


class Batch(BaseModel):
    id: UUID
    events: list[Span] = Field(min_length=1, max_length=100)


@router.post("/v1/ingest/batches", status_code=202)
async def ingest(request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401)
    project = await run_in_threadpool(resolve, auth[7:])
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1048576:
            raise HTTPException(413)
        raw.extend(chunk)
    try:
        batch = Batch.model_validate_json(raw)
    except ValidationError as exc:
        loc = exc.errors(include_input=False)[0]["loc"]
        return JSONResponse(
            {"error": "invalid_batch", "event_index": loc[1] if len(loc) > 1 else None},
            422,
        )
    digest = hashlib.sha256(raw).hexdigest()
    return await run_in_threadpool(persist, project, batch, digest)


def persist(project, batch, digest):
    now = datetime.now(UTC)
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (project,))
        old = db.execute(
            "select digest,receipt from jobs where batch=%s", (batch.id,)
        ).fetchone()
        policy = settings(db)
        if old:
            if old[0] != digest:
                raise HTTPException(409)
            return {"receipt": old[1]}
        if (
            db.execute(
                "select count(*) from jobs where created>now()-interval '1 minute'"
            ).fetchone()[0]
            >= policy.quota
        ):
            return JSONResponse({"error": "quota"}, 429, headers={"Retry-After": "60"})
        accepted = []
        stamps = {}
        signatures = {}
        events = {}
        for index, span in enumerate(batch.events):
            start = span.root_start
            if (
                (
                    start
                    and not now - timedelta(hours=24)
                    <= start
                    <= now + timedelta(minutes=5)
                )
                or span.id == span.parent
                or (span.id == span.trace) != (span.parent is None)
            ):
                db.rollback()
                return JSONResponse(
                    {"error": "invalid_event", "event_index": index}, 422
                )
            stamps.setdefault(span.trace, start or now)
            key = (span.trace, span.id, span.revision)
            signature = hashlib.sha256(span.model_dump_json().encode()).hexdigest()
            if signatures.setdefault(key, signature) != signature:
                raise HTTPException(409)
            events[key] = span
        traces = sorted(stamps)
        db.execute(
            "select pg_advisory_xact_lock(hashtext(t::text)) from unnest(%s::uuid[]) t order by t",
            (traces,),
        )
        db.execute(
            """insert into trace_registry(trace,started) select * from unnest(%s::uuid[],%s::timestamptz[])
        on conflict do nothing""",
            (traces, [stamps[t] for t in traces]),
        )
        actual = dict(
            db.execute(
                "select trace,started from trace_registry where trace=any(%s)",
                (traces,),
            ).fetchall()
        )
        for index, span in enumerate(batch.events):
            if (
                span.root_start
                and span.root_start.astimezone(UTC).date()
                != actual[span.trace].astimezone(UTC).date()
            ):
                db.rollback()
                return JSONResponse(
                    {"error": "root_date_conflict", "event_index": index}, 422
                )
        identifiers, ids, revisions = zip(*events, strict=True)
        inserted = set(
            db.execute(
                """insert into event_receipts(trace,id,revision,digest)
        select * from unnest(%s::uuid[],%s::uuid[],%s::int[],%s::text[])
        on conflict do nothing returning trace,id,revision""",
                (
                    list(identifiers),
                    list(ids),
                    list(revisions),
                    list(signatures.values()),
                ),
            ).fetchall()
        )
        if len(inserted) != len(events):
            for trace, uid, revision, saved in db.execute(
                """select trace,id,revision,digest from event_receipts
            join unnest(%s::uuid[],%s::uuid[],%s::int[]) as input(trace,id,revision) using(trace,id,revision)""",
                (list(identifiers), list(ids), list(revisions)),
            ):
                if signatures[(trace, uid, revision)] != saved:
                    raise HTTPException(409)
        deleted = {
            r[0]
            for r in db.execute(
                "select trace from deletions where trace=any(%s)", (traces,)
            )
        }
        payloads = []
        for key, span in events.items():
            if key not in inserted or span.trace in deleted:
                continue
            event = span.model_dump(mode="json", exclude={"content"})
            if policy.capture and (content := sanitize(span.content)):
                payloads.append((span, content))
                event["captured"] = True
            accepted.append(event)
        if payloads:
            store_payloads(db, project, payloads, policy.content_days)
        if inserted:
            db.execute(
                "delete from assessments where trace=any(%s)",
                (list({k[0] for k in inserted}),),
            )
        row = db.execute(
            "insert into jobs(batch,digest,body) values(%s,%s,%s) returning receipt",
            (batch.id, digest, Jsonb(accepted) if accepted else None),
        ).fetchone()
    return {"receipt": row[0]}


@router.get("/v1/ingest/receipts/{receipt}")
def receipt_state(receipt: UUID, request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401)
    with scoped(resolve(auth[7:])) as db:
        row = db.execute(
            """select case when body is null then 'processed'
            when attempts>=5 and due<=now() then 'failed' else 'pending' end
        from jobs where receipt=%s and created>now()-interval '48 hours'""",
            (receipt,),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return {"state": row[0]}
