import hashlib
import hmac
import os
import secrets
from contextlib import contextmanager
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg_pool import ConnectionPool

from packages.domain.roles import permits, roles

router = APIRouter()


_pool: ConnectionPool | None = None
_pool_lock = Lock()


def connect():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ConnectionPool(
                os.environ["APP_URL"],
                min_size=1,
                max_size=16,
                timeout=10,
                open=True,
                kwargs={"connect_timeout": 3, "prepare_threshold": None},
            )
        return _pool.connection()


def close_pool():
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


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
    if os.getenv("OIDC_ISSUER"):
        if request.method != "GET" and (
            not os.getenv("PUBLIC_ORIGIN")
            or request.headers.get("origin") != os.getenv("PUBLIC_ORIGIN")
        ):
            raise HTTPException(403)
        return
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
    if os.getenv("OIDC_ISSUER") or os.getenv("LOCAL_DEMO") != "1" or role not in roles:
        raise HTTPException(404)
    session(response, "dev-" + role)
    return {"role": role}


def session(response, subject):
    token = secrets.token_urlsafe(32)
    with connect() as db:
        db.execute(
            "insert into sessions(token,subject) values(%s,%s)",
            (digest(token), subject),
        )
    response.set_cookie("sid", token, secure=True, httponly=True, samesite="strict")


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
            "select * from authorized_member(%s,%s)",
            (digest(request.cookies.get("sid", "")), project),
        ).fetchone()
        if not row or (os.getenv("OIDC_ISSUER") and not row[0].startswith("oidc:")):
            raise HTTPException(404)
        if not permits(row[1], minimum):
            raise HTTPException(403)
        return row[0]


def sign(key):
    return hmac.digest(os.environ["KEY_PEPPER"].encode(), key.encode(), "sha256").hex()


def resolve(key, scope="ingest"):
    with connect() as db:
        row = db.execute(
            "select * from scoped_key(%s,%s)",
            (key.partition(".")[0], scope),
        ).fetchone()
        if not row or not hmac.compare_digest(sign(key), row[0]):
            raise HTTPException(401)
        return row[1]


@router.post("/v1/projects/{project}/keys")
def issue(
    project: str,
    request: Request,
    scope: Literal["ingest", "runner", "ci", "prompt"] = "ingest",
):
    actor = authorize(request, project, "admin")
    return create_key(project, actor, scope=scope)


def create_key(project, actor, replace=None, scope="ingest"):
    prefix = secrets.token_hex(10)
    key = prefix + "." + secrets.token_urlsafe(32)
    with scoped(project) as db:
        if replace:
            old = db.execute(
                "update keys set revoked=true where prefix=%s and not revoked and expires>now() returning scope",
                (replace,),
            ).fetchone()
            if not old:
                raise HTTPException(404)
            scope = old[0]
            db.execute(
                "insert into audit(actor,action) values(%s,%s)",
                (actor, "rotate " + replace),
            )
        db.execute(
            "insert into keys(prefix,digest,project_id,scope,expires) values(%s,%s,%s,%s,now()+interval '30 days')",
            (prefix, sign(key), project, scope),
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


@router.post("/v1/projects/{project}/keys/{prefix}/rotate")
def rotate(project: str, prefix: str, request: Request):
    return create_key(project, authorize(request, project, "admin"), prefix)


@router.get("/v1/projects/{project}/keys")
def list_keys(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return [
            row[0]
            for row in db.execute(
                """select jsonb_build_object('prefix',prefix,'scope',scope,'expires',expires,'active',not revoked and expires>now()) from keys order by expires desc limit 100"""
            )
        ]


@router.get("/v1/projects/{project}/audit")
def history(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return db.execute(
            "select created,actor,action from audit order by created desc limit 100"
        ).fetchall()


@router.get("/v1/projects/{project}/queue")
def queue(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        pending, dead, age = db.execute(
            """select count(*) filter(where attempts<5),count(*) filter(where attempts>=5 and due<=now()),extract(epoch from now()-min(created)) from jobs where body is not null"""
        ).fetchone()
        return {"pending": pending, "dead": dead, "oldest_seconds": age}
