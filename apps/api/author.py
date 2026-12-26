import csv
import io
import json
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Header, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError, field_validator

from apps.api.access import authorize, scoped
from apps.api.experiments import Experiment, enqueue, validate_config
from apps.api.lab import bind_request, fingerprint
from packages.domain.checks import validate_schema

router = APIRouter(prefix="/v1/projects/{project}")


class Import(BaseModel):
    format: Literal["csv", "jsonl"]
    content: str = Field(max_length=1048576)
    consent: Literal[True]
    publish: bool = False


class Case(BaseModel):
    tags: list[Annotated[str, Field(pattern="^[A-Za-z0-9_-]{1,64}$")]] = Field(
        default_factory=list, max_length=32
    )
    tool: str | None = Field(None, max_length=4096)
    output_schema: dict | None = None

    @field_validator("output_schema")
    @classmethod
    def check_schema(cls, value):
        return validate_schema(value) if value is not None else None

    external_id: str = Field(pattern="^[a-zA-Z0-9_-]{1,80}$")
    input: str = Field(min_length=1, max_length=4096)
    expected: str = Field(min_length=1, max_length=4096)
    evidence: str = Field(default="", max_length=4096)
    severity: Literal["normal", "critical"] = "normal"
    split: Literal["development", "held-out"] = "development"
    required_tools: list[str] = Field(default_factory=list, max_length=32)
    forbidden_tools: list[str] = Field(default_factory=list, max_length=32)
    ordered_tools: list[str] = Field(default_factory=list, max_length=32)


@router.post("/imports")
def upload(
    project: str,
    request: Request,
    draft: Import,
    idempotency_key: Annotated[UUID | None, Header()] = None,
):
    actor = authorize(request, project, "engineer")
    cases: list[dict] = []
    errors = []
    seen = set()
    csv_mode = draft.format == "csv"
    lines = (
        csv.DictReader(io.StringIO(draft.content))
        if csv_mode
        else draft.content.splitlines()
    )
    try:
        for n, row in enumerate(lines, 2 if csv_mode else 1):
            if n > 1000 + int(csv_mode):
                raise HTTPException(413)
            try:
                case = Case.model_validate(
                    json.loads(row) if isinstance(row, str) else row
                )
                if case.external_id in seen:
                    errors.append({"row": n, "reason": "duplicate external ID"})
                    continue
                seen.add(case.external_id)
                cases.append({"id": len(cases), **case.model_dump()})
            except (ValidationError, ValueError):
                errors.append({"row": n, "reason": "invalid case"})
    except csv.Error:
        raise HTTPException(422)
    if not cases and not errors:
        raise HTTPException(422)
    if not draft.publish or errors:
        return {"errors": errors, "count": len(cases), "preview": cases[:5]}
    manifest = {"source": "import", "consent": True, "cases": cases}
    uid = fingerprint(manifest)
    with scoped(project) as db:
        bind_request(db, "import", idempotency_key, uid)
        db.execute(
            "insert into snapshots(id,author,manifest) values(%s,%s,%s) on conflict do nothing",
            (uid, actor, Jsonb(manifest)),
        )
    return {"id": uid, "count": len(cases)}


@router.get("/snapshots")
def snapshots(project: str, request: Request):
    authorize(request, project, "reviewer")
    with scoped(project) as db:
        return [
            r[0]
            for r in db.execute(
                """select jsonb_build_object('id',id,'author',author,'created',created,'source',manifest->>'source','count',jsonb_array_length(manifest->'cases'),'prompt',manifest->>'prompt') from snapshots order by created desc limit 100"""
            )
        ]


class Promotion(BaseModel):
    snapshot: str
    approved_run: str | None = None
    note: str = Field(default="", max_length=256)


@router.get("/labels/{label}")
def resolve_label(project: str, label: str, request: Request):
    authorize(request, project, "reviewer")
    with scoped(project) as db:
        history = [
            r[0]
            for r in db.execute(
                "select to_jsonb(p) from prompt_history p where label=%s order by revision desc limit 50",
                (label,),
            )
        ]
    return {"revision": history[0]["revision"] if history else 0, "history": history}


@router.put("/labels/{label}")
def promote(
    project: str,
    label: str,
    request: Request,
    data: Promotion,
    if_match: int = Header(ge=0),
):
    actor = authorize(
        request, project, "admin" if label == "production" else "engineer"
    )
    if (
        not label.isascii()
        or not label.islower()
        or not label.replace("-", "").isalnum()
        or len(label) > 64
    ):
        raise HTTPException(422)
    with scoped(project) as db:
        db.execute(
            "select pg_advisory_xact_lock(hashtext(%s))", (project + ":" + label,)
        )
        previous = db.execute(
            "select coalesce(max(revision),0) from prompt_history where label=%s",
            (label,),
        ).fetchone()[0]
        if previous != if_match:
            raise HTTPException(412)
        if not db.execute(
            "select 1 from snapshots where id=%s and manifest ? 'prompt'",
            (data.snapshot,),
        ).fetchone():
            raise HTTPException(404)
        if (
            label == "production"
            and not db.execute(
                """select 1 from runs where id=%s and snapshot=%s and report->'gate'->>'decision'='pass' and report->>'provider'='customer' and report->>'exploratory'='false' and report->>'label_revision'=%s""",
                (data.approved_run, data.snapshot, str(previous)),
            ).fetchone()
        ):
            raise HTTPException(409)
        db.execute(
            "insert into prompt_history(label,revision,snapshot,actor,note,approved_run) values(%s,%s,%s,%s,%s,%s)",
            (label, previous + 1, data.snapshot, actor, data.note, data.approved_run),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)", (actor, "promote " + label)
        )
        rule = db.execute(
            "select config from publication_rules where label=%s for share", (label,)
        ).fetchone()
        if rule:
            if not db.execute(
                "select 1 from memberships where subject=%s and role='admin'", (actor,)
            ).fetchone():
                raise HTTPException(403)
            trigger = uuid5(
                NAMESPACE_URL,
                f"tracely/{project}/{label}/{previous + 1}/{data.snapshot}",
            )
            run = enqueue(
                db,
                Experiment.model_validate({**rule[0], "snapshot": data.snapshot}),
                trigger,
            )
            return {
                "revision": previous + 1,
                "snapshot": data.snapshot,
                "experiment": run["id"],
            }
    return {"revision": previous + 1, "snapshot": data.snapshot}


@router.get("/prompts/{label}")
def prompt(project: str, label: str, request: Request):
    from apps.api.experiments import machine

    if machine(request, "prompt") != project:
        raise HTTPException(404)
    with scoped(project) as db:
        row = db.execute(
            """select h.snapshot,h.revision,s.manifest->>'prompt',s.manifest->'variables' from prompt_history h
        join snapshots s on s.project_id=h.project_id and s.id=h.snapshot where h.label=%s order by h.revision desc limit 1""",
            (label,),
        ).fetchone()
    if not row:
        raise HTTPException(404)
    return {
        "snapshot": row[0],
        "revision": row[1],
        "template": row[2],
        "variables": row[3] or {"order": "string"},
    }


class Derived(BaseModel):
    case: Case
    consent: Literal[True]


@router.post("/traces/{trace}/cases")
def derive(project: str, trace: UUID, request: Request, data: Derived):
    actor = authorize(request, project, "engineer")
    manifest = {
        "source": "trace",
        "trace": str(trace),
        "consent": True,
        "cases": [{"id": 0, **data.case.model_dump()}],
    }
    uid = fingerprint(manifest)
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (str(trace),))
        if not db.execute(
            "select 1 from spans where trace=%s and id=trace", (trace,)
        ).fetchone():
            raise HTTPException(404)
        db.execute(
            "insert into snapshots(id,author,manifest) values(%s,%s,%s) on conflict do nothing",
            (uid, actor, Jsonb(manifest)),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "create case " + uid),
        )
    return {"id": uid}


@router.put("/publication-rules/{label}")
def publication_rule(
    project: str,
    label: Literal["staging", "production"],
    request: Request,
    data: Experiment,
):
    actor = authorize(request, project, "admin")
    validate_config(data)
    with scoped(project) as db:
        db.execute(
            "select pg_advisory_xact_lock(hashtext(%s))", (project + ":" + label,)
        )
        db.execute(
            """insert into publication_rules(label,config) values(%s,%s)
        on conflict(project_id,label) do update set config=excluded.config""",
            (label, Jsonb(data.model_dump(mode="json", exclude={"snapshot"}))),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "enable publication trigger " + label),
        )
    return {"enabled": True}


@router.get("/publication-rules")
def rules(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return dict(db.execute("select label,config from publication_rules").fetchall())


@router.delete("/publication-rules/{label}")
def stop_rule(project: str, label: Literal["staging", "production"], request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        db.execute(
            "select pg_advisory_xact_lock(hashtext(%s))", (project + ":" + label,)
        )
        db.execute("delete from publication_rules where label=%s", (label,))
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "disable publication trigger " + label),
        )
    return {"enabled": False}
