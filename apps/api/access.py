import hashlib
import hmac
import os
import secrets
from contextlib import contextmanager

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response

router = APIRouter()
roles = ["viewer", "reviewer", "engineer", "admin"]


def connect():
    return psycopg.connect(os.environ["APP_URL"])


@contextmanager
def scoped(project):
    with connect() as db:
        if not db.execute(
            "select set_config('app.org',organization_id,true), set_config('app.project',id,true) from projects where id=%s",
            (project,),
        ).fetchone():
            raise HTTPException(404)
        yield db


def origin(request):
    if request.method != "GET" and request.headers.get("origin") not in (
        "http://localhost:5173",
        "https://localhost:5173",
        "http://127.0.0.1:5173",
    ):
        raise HTTPException(403)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/dev/login/{role}")
def login(role: str, request: Request, response: Response):
    origin(request)
    if os.getenv("LOCAL_DEMO") != "1" or role not in roles:
        raise HTTPException(404)
    token = secrets.token_urlsafe(32)
    with connect() as db:
        db.execute(
            "insert into sessions(token,subject) values(%s,%s)",
            (digest(token), "dev-" + role),
        )
    response.set_cookie("sid", token, secure=True, httponly=True, samesite="strict")
    return {"role": role}


@router.post("/logout")
def logout(request: Request, response: Response):
    origin(request)
    with connect() as db:
        db.execute(
            "delete from sessions where token=%s",
            (digest(request.cookies.get("sid", "")),),
        )
    response.delete_cookie("sid")


def authorize(request, project, minimum="viewer"):
    origin(request)
    with connect() as db:
        row = db.execute(
            "select subject,role from sessions join memberships using(subject) where token=%s and expires>now() and project_id=%s",
            (digest(request.cookies.get("sid", "")), project),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        if roles.index(row[1]) < roles.index(minimum):
            raise HTTPException(403)
        return row[0]


def sign(key):
    return hmac.digest(os.environ["KEY_PEPPER"].encode(), key.encode(), "sha256").hex()


def resolve(key):
    with connect() as db:
        row = db.execute(
            "select digest,project_id from keys where prefix=%s and scope='ingest' and not revoked and expires>now()",
            (key.partition(".")[0],),
        ).fetchone()
        if not row or not hmac.compare_digest(sign(key), row[0]):
            raise HTTPException(401)
        return row[1]


@router.post("/v1/projects/{project}/keys")
def issue(project: str, request: Request):
    actor = authorize(request, project, "admin")
    prefix = secrets.token_hex(10)
    key = prefix + "." + secrets.token_urlsafe(32)
    with scoped(project) as db:
        db.execute(
            "insert into keys(prefix,digest,project_id,scope,expires) values(%s,%s,%s,'ingest',now()+interval '30 days')",
            (prefix, sign(key), project),
        )
        db.execute(
            "insert into audit(project_id,actor,action) values(%s,%s,%s)",
            (project, actor, "issue " + prefix),
        )
    return {"key": key}


@router.delete("/v1/projects/{project}/keys/{prefix}")
def revoke(project: str, prefix: str, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        if not db.execute(
            "update keys set revoked=true where project_id=%s and prefix=%s returning prefix",
            (project, prefix),
        ).fetchone():
            raise HTTPException(404)
        db.execute(
            "insert into audit(project_id,actor,action) values(%s,%s,%s)",
            (project, actor, "revoke " + prefix),
        )
