"""Publish typed templates together with the rendered evaluation cases."""

from difflib import unified_diff
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError
from tracely.templates import render

from apps.api.access import authorize, scoped
from apps.api.author import Case
from apps.api.lab import bind_request, fingerprint

router = APIRouter(prefix="/v1/projects/{project}")


class Template(BaseModel):
    template: str = Field(min_length=1, max_length=2048)
    variables: dict[str, Literal["string", "number", "integer", "boolean"]] = Field(
        min_length=1, max_length=32
    )
    rows: list[dict] = Field(min_length=1, max_length=1000)
    note: str = Field(min_length=1, max_length=256)
    previous: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    consent: Literal[True]
    publish: bool = False


@router.post("/templates")
def publish(
    project: str,
    request: Request,
    draft: Template,
    idempotency_key: Annotated[UUID | None, Header()] = None,
):
    actor = authorize(request, project, "engineer")
    cases: list[dict] = []
    seen = set()
    for row in draft.rows:
        try:
            text = render(draft.template, draft.variables, row.get("variables"))
            case = Case.model_validate({**row, "input": text})
        except (ValueError, ValidationError, TypeError, OverflowError) as exc:
            raise HTTPException(422) from exc
        if case.external_id in seen:
            raise HTTPException(422)
        seen.add(case.external_id)
        cases.append({"id": len(cases), **case.model_dump()})
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {k: {"type": v} for k, v in draft.variables.items()},
        "required": sorted(draft.variables),
    }
    manifest = {
        "source": "template",
        "prompt": draft.template,
        "variables": draft.variables,
        "input_schema": schema,
        "cases": cases,
        "consent": True,
        "note": draft.note,
        "previous": draft.previous,
    }
    uid = fingerprint(manifest)
    with scoped(project) as db:
        previous = ""
        if draft.previous:
            before = db.execute(
                "select manifest->>'prompt' from snapshots where id=%s and manifest ? 'prompt'",
                (draft.previous,),
            ).fetchone()
            if not before:
                raise HTTPException(404)
            previous = before[0]
        if not draft.publish:
            return {
                "preview": cases[:5],
                "count": len(cases),
                "schema": schema,
                "diff": list(
                    unified_diff(
                        previous.splitlines(),
                        draft.template.splitlines(),
                        fromfile="previous",
                        tofile="draft",
                        lineterm="",
                    )
                ),
                "digest": uid,
            }
        bind_request(db, "template", idempotency_key, uid)
        db.execute(
            "insert into snapshots(id,author,manifest) values(%s,%s,%s) on conflict do nothing",
            (uid, actor, Jsonb(manifest)),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "publish template " + uid),
        )
    return {"id": uid}
