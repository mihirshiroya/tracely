import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from apps.api.access import resolve, scoped

router = APIRouter()


class Span(BaseModel):
    id: UUID
    trace: UUID
    parent: UUID | None = None
    kind: Literal["workflow", "agent", "graph", "tool", "retrieval", "llm"]
    name: Literal["support", "order", "policy", "refund", "model", "other"] = "other"
    status: Literal["success", "error", "running", "canceled", "incomplete", "timeout"]
    duration_ms: int | None = Field(default=None, ge=0)
    offset_ms: int = Field(default=0, ge=0)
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
    project = resolve(auth[7:])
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
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (project,))
        old = db.execute(
            "select digest,receipt from jobs where batch=%s", (batch.id,)
        ).fetchone()
        if old:
            if old[0] != digest:
                raise HTTPException(409)
            return {"receipt": old[1]}
        if (
            db.execute(
                "select count(*) from jobs where created>now()-interval '1 minute'"
            ).fetchone()[0]
            >= 300
        ):
            return JSONResponse({"error": "quota"}, 429, headers={"Retry-After": "60"})
        row = db.execute(
            "insert into jobs(batch,digest,body) values(%s,%s,%s) returning receipt",
            (batch.id, digest, Jsonb(batch.model_dump(mode="json")["events"])),
        ).fetchone()
    return {"receipt": row[0]}
