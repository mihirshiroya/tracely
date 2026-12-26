import hashlib
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api.access import authorize, scoped

router = APIRouter(prefix="/v1/projects/{project}")


class Draft(BaseModel):
    consent: Literal[True]
    prompt: str = Field(
        min_length=1, max_length=250, pattern=r"^[^{}]*\{order\}[^{}]*$"
    )


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@router.post("/snapshots")
def save(project: str, request: Request, draft: Draft):
    actor = authorize(request, project, "engineer")
    if project != "demo":
        raise HTTPException(404)
    cases = [
        {
            "id": i,
            "input": draft.prompt.replace("{order}", f"order-{i}"),
            "expected": "defer",
            "tool": "timeout",
            "evidence": "Refunds require a confirmed order.",
        }
        for i in range(120)
    ]
    manifest = {
        "source": "refund",
        "prompt": draft.prompt,
        "consent": draft.consent,
        "cases": cases,
    }
    uid = fingerprint(manifest)
    with scoped(project) as db:
        db.execute(
            "insert into snapshots(id,author,manifest) values(%s,%s,%s) on conflict do nothing",
            (uid, actor, Jsonb(manifest)),
        )
    return {"id": uid}


@router.get("/snapshots/{uid}")
def read(project: str, uid: str, request: Request):
    authorize(request, project, "reviewer")
    with scoped(project) as db:
        row = db.execute(
            "select manifest from snapshots where id=%s", (uid,)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return row[0]
