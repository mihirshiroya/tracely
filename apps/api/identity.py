import os
import secrets
from typing import Literal

import psycopg
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api.access import authorize, connect, digest, origin, scoped, session

router = APIRouter()


def identity():
    issuer = os.getenv("OIDC_ISSUER", "")
    site = os.getenv("PUBLIC_ORIGIN", "")
    if (
        not issuer.startswith("https://")
        or not site.startswith("https://")
        or not os.getenv("OIDC_CLIENT_ID")
    ):
        raise HTTPException(503)
    oauth = OAuth()
    client = oauth.register(
        "tracely",
        client_id=os.environ["OIDC_CLIENT_ID"],
        client_secret=os.getenv("OIDC_CLIENT_SECRET") or None,
        server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid", "code_challenge_method": "S256"},
    )
    return client, issuer, site


@router.get("/auth/login")
async def redirect(request: Request):
    client, issuer, site = identity()
    metadata = await client.load_server_metadata()
    if metadata.get("issuer") != issuer or not all(
        metadata.get(k, "").startswith("https://")
        for k in ("authorization_endpoint", "token_endpoint", "jwks_uri")
    ):
        raise HTTPException(503)
    request.scope["session"] = {}
    response = await client.authorize_redirect(request, site + "/api/auth/callback")
    binding = secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("delete from login_states where expires<=now()")
        db.execute(
            "insert into login_states(token,data) values(%s,%s)",
            (digest(binding), Jsonb(request.session)),
        )
    response.set_cookie(
        "oidc", binding, max_age=300, secure=True, httponly=True, samesite="lax"
    )
    return response


@router.get("/auth/callback")
async def callback(request: Request):
    client, issuer, site = identity()
    with connect() as db:
        row = db.execute(
            "delete from login_states where token=%s and expires>now() returning data",
            (digest(request.cookies.get("oidc", "")),),
        ).fetchone()
    if not row:
        raise HTTPException(403)
    request.scope["session"] = row[0]
    try:
        metadata = await client.load_server_metadata()
        if metadata.get("issuer") != issuer or not all(
            metadata.get(k, "").startswith("https://")
            for k in ("token_endpoint", "jwks_uri")
        ):
            raise HTTPException(403)
        token = await client.authorize_access_token(request)
        claims = token["userinfo"]
        if claims["iss"] != issuer or not claims["sub"]:
            raise HTTPException(403)
    except Exception as exc:
        raise HTTPException(403) from exc
    response = RedirectResponse(site + "/", status_code=303)
    response.delete_cookie("oidc")
    session(response, "oidc:" + digest(issuer + "\n" + claims["sub"]))
    return response


@router.get("/session")
def who(request: Request):
    with connect() as db:
        token = digest(request.cookies.get("sid", ""))
        actor = db.execute(
            "select subject from sessions where token=%s and expires>now()", (token,)
        ).fetchone()
        if actor and actor[0].startswith("oidc:") != bool(os.getenv("OIDC_ISSUER")):
            actor = None
            token = ""
        invitations = db.execute(
            "select * from pending_invites(%s)", (token,)
        ).fetchall()
        projects = db.execute(
            """select u.id,u.organization_id,u.role,p.environment,coalesce(p.parent_project,p.id),owns_project_org(%s,p.id)
        from user_projects(%s) u join projects p on p.id=u.id order by u.id""",
            (token, token),
        ).fetchall()
    managed = bool(os.getenv("OIDC_ISSUER"))
    return {
        "projects": [
            {
                "id": p,
                "organization": org,
                "role": role,
                "environment": env,
                "group": group,
                "owner": owner,
            }
            for p, org, role, env, group, owner in projects
        ],
        "managed": managed,
        "subject": actor[0] if actor else None,
        "invitations": invitations,
        "local": not managed and os.getenv("LOCAL_DEMO") == "1",
    }


class NewProject(BaseModel):
    name: str = Field(pattern="^[a-z][a-z0-9-]{2,48}$")


@router.post("/v1/projects/{project}/projects")
def create(project: str, request: Request, data: NewProject):
    authorize(request, project, "admin")
    try:
        with connect() as db:
            if not db.execute(
                "select create_project(%s,%s,%s)",
                (digest(request.cookies["sid"]), project, data.name),
            ).fetchone()[0]:
                raise HTTPException(403)
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409) from exc
    return {"id": data.name}


class Invite(BaseModel):
    subject: str = Field(
        pattern="^(oidc:[a-f0-9]{64}|dev-(viewer|reviewer|engineer|admin))$"
    )
    role: Literal["viewer", "reviewer", "engineer"]


@router.post("/v1/projects/{project}/invitations")
def invite(project: str, request: Request, data: Invite):
    actor = authorize(request, project, "admin")
    if data.subject.startswith("oidc:") != bool(os.getenv("OIDC_ISSUER")):
        raise HTTPException(422)
    with scoped(project) as db:
        if db.execute(
            "select 1 from memberships where subject=%s", (data.subject,)
        ).fetchone():
            raise HTTPException(409)
        db.execute(
            """insert into invitations(subject,role) values(%s,%s) on conflict(project_id,subject)
        do update set role=excluded.role,expires=excluded.expires""",
            (data.subject, data.role),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "invite " + data.subject + " " + data.role),
        )
    return {"invited": True}


@router.post("/v1/invitations/{project}")
def accept(project: str, request: Request):
    origin(request)
    if not who(request)["subject"]:
        raise HTTPException(403)
    with connect() as db:
        if not db.execute(
            "select accept_invite(%s,%s)", (digest(request.cookies["sid"]), project)
        ).fetchone()[0]:
            raise HTTPException(404)
    return {"id": project}


class Organization(NewProject):
    initial: str = Field(pattern="^[a-z][a-z0-9-]{2,48}$")


@router.post("/v1/projects/{project}/organizations")
def found(project: str, request: Request, data: Organization):
    authorize(request, project, "admin")
    try:
        with connect() as db:
            if not db.execute(
                "select found_organization(%s,%s,%s)",
                (digest(request.cookies["sid"]), data.name, data.initial),
            ).fetchone()[0]:
                raise HTTPException(403)
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409) from exc
    return {"organization": data.name, "id": data.initial}


@router.get("/v1/projects/{project}/members")
def members(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return [
            {"subject": subject, "role": role, "pending": pending}
            for subject, role, pending in db.execute(
                """select subject,role,false from memberships union all
            select subject,role,true from invitations where expires>now() order by 1"""
            )
        ]


class MemberChange(BaseModel):
    subject: str = Field(max_length=80)
    action: Literal["viewer", "reviewer", "engineer", "admin", "remove", "revoke"]


@router.post("/v1/projects/{project}/members")
def change_member(project: str, request: Request, data: MemberChange):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(9,hashtext(%s))", (project,))
        if (
            data.subject == actor
            or not db.execute(
                "select 1 from memberships where subject=%s and role='admin'", (actor,)
            ).fetchone()
        ):
            raise HTTPException(403)
        if data.action != "revoke":
            target = db.execute(
                "select role from memberships where subject=%s for update",
                (data.subject,),
            ).fetchone()
            if not target:
                raise HTTPException(404)
            if (
                "admin" in (target[0], data.action)
                and not db.execute(
                    "select owns_project_org(%s,%s)",
                    (digest(request.cookies["sid"]), project),
                ).fetchone()[0]
            ):
                raise HTTPException(403)
        if data.action == "revoke":
            result = db.execute(
                "delete from invitations where subject=%s", (data.subject,)
            )
        elif data.action == "remove":
            result = db.execute(
                "delete from memberships where subject=%s", (data.subject,)
            )
        else:
            result = db.execute(
                "update memberships set role=%s where subject=%s",
                (data.action, data.subject),
            )
        if not result.rowcount:
            raise HTTPException(404)
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"member {data.action} {data.subject}"),
        )
    return {"updated": True}


class Environment(NewProject):
    environment: Literal["staging", "production"]


@router.post("/v1/projects/{project}/environments")
def provision(project: str, request: Request, data: Environment):
    authorize(request, project, "admin")
    try:
        with connect() as db:
            if not db.execute(
                "select provision_environment(%s,%s,%s,%s)",
                (digest(request.cookies["sid"]), project, data.name, data.environment),
            ).fetchone()[0]:
                raise HTTPException(403)
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409) from exc
    return {"id": data.name, "environment": data.environment}
