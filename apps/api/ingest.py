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
from apps.api.privacy import settings, store_payload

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
            event = span.model_dump(mode="json")
            content = sanitize(event.pop("content", None)) if policy.capture else {}
            signature = hashlib.sha256(span.model_dump_json().encode()).hexdigest()
            registered = db.execute(
                "insert into trace_registry(trace,started) values(%s,%s) on conflict do nothing returning started",
                (span.trace, start or now),
            ).fetchone()
            if not registered and start:
                previous = db.execute(
                    "select started from trace_registry where trace=%s", (span.trace,)
                ).fetchone()[0]
                if start.astimezone(UTC).date() != previous.astimezone(UTC).date():
                    db.rollback()
                    return JSONResponse(
                        {"error": "root_date_conflict", "event_index": index}, 422
                    )
            receipt = db.execute(
                """insert into event_receipts(trace,id,revision,digest) values(%s,%s,%s,%s)
            on conflict do nothing returning id""",
                (span.trace, span.id, span.revision, signature),
            ).fetchone()
            if receipt:
                if content:
                    db.execute(
                        "select pg_advisory_xact_lock(hashtext(%s))", (str(span.trace),)
                    )
                    if not db.execute(
                        "select 1 from deletions where trace=%s", (span.trace,)
                    ).fetchone():
                        store_payload(db, project, span, content, policy.content_days)
                        event["captured"] = True
                db.execute("delete from assessments where trace=%s", (span.trace,))
                accepted.append(event)
            elif (
                db.execute(
                    "select digest from event_receipts where trace=%s and id=%s and revision=%s",
                    (span.trace, span.id, span.revision),
                ).fetchone()[0]
                != signature
            ):
                raise HTTPException(409)
        row = db.execute(
            "insert into jobs(batch,digest,body) values(%s,%s,%s) returning receipt",
            (batch.id, digest, Jsonb(accepted) if accepted else None),
        ).fetchone()
    return {"receipt": row[0]}
