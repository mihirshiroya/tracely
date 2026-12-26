import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api.access import authorize, scoped
from packages.domain.gate import gate
from packages.domain.judge import score
from packages.domain.runs import compare

router = APIRouter(prefix="/v1/projects/{project}")


class Draft(BaseModel):
    consent: Literal[True]
    prompt: str = Field(
        min_length=1, max_length=250, pattern=r"^[^{}]*\{order\}[^{}]*$"
    )


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@router.post("/snapshots")
def save(
    project: str,
    request: Request,
    draft: Draft,
    idempotency_key: Annotated[UUID | None, Header()] = None,
):
    actor = authorize(request, project, "engineer")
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
        bind_request(db, "snapshot", idempotency_key, uid)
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
        if row[0].get("source") == "deleted":
            raise HTTPException(410)
        return row[0]


@router.post("/snapshots/{uid}/runs/{candidate}")
def run(
    project: str, uid: str, request: Request, candidate: Literal["broken", "fixed"]
):
    authorize(request, project, "engineer")
    manifest = read(project, uid, request)
    run_id = fingerprint([uid, candidate, "refund-gate-v2"])
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (run_id,))
        existing = db.execute(
            "select report from runs where id=%s", (run_id,)
        ).fetchone()
        if existing:
            return existing[0]
        report = {"id": run_id, **compare(manifest, candidate)}
        report["gate"] = gate(report["trials"], candidate, total=len(manifest["cases"]))
        db.execute(
            "insert into runs(id,snapshot,report) values(%s,%s,%s)",
            (run_id, uid, Jsonb(report)),
        )
    return report


@router.get("/review")
def review(project: str, request: Request):
    authorize(request, project, "reviewer")
    if project != "demo":
        raise HTTPException(404)
    evidence = {"policy": "Refunds require a confirmed order."}
    with scoped(project) as db:
        claim = db.execute(
            "select payload->'claims'->0->>'text' from demo where name='refund'"
        ).fetchone()[0]
    return {
        "claim": claim,
        "evidence": evidence,
        **score([{"label": "unsupported"}], evidence),
    }


@router.post("/review/{decision}")
def decide(
    project: str, request: Request, decision: Literal["confirm", "overturn", "abstain"]
):
    actor = authorize(request, project, "reviewer")
    review(project, request)
    with scoped(project) as db:
        db.execute(
            "insert into reviews(actor,rubric,decision) values(%s,'refund-v1',%s)",
            (actor, decision),
        )
    return {"decision": decision}


def bind_request(db, operation, key, uid):
    if (
        key is not None
        and not db.execute(
            """insert into publication_requests(operation,request_id,digest) values(%s,%s,%s)
    on conflict do nothing returning digest""",
            (operation, key, uid),
        ).fetchone()
        and (
            db.execute(
                "select digest from publication_requests where operation=%s and request_id=%s",
                (operation, key),
            ).fetchone()[0]
            != uid
        )
    ):
        raise HTTPException(409)
