from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field

from apps.api.access import authorize, resolve, scoped
from packages.domain.checks import evaluate
from packages.domain.gate import gate

router = APIRouter()


class Experiment(BaseModel):
    snapshot: str
    baseline: str = Field(pattern="^[0-9a-f]{40}$")
    candidate: str = Field(pattern="^[0-9a-f]{40}$")
    repetitions: int = Field(ge=1, le=10)
    budget: Decimal = Field(gt=0, max_digits=24, decimal_places=12)
    max_per_trial: Decimal = Field(gt=0, max_digits=24, decimal_places=12)


class Submission(BaseModel):
    token: UUID
    output: str | None = Field(None, max_length=4096)
    tools: list[str] | None = Field(None, max_length=100)
    latency_ms: int = Field(ge=0, le=86400000)
    usd: Decimal = Field(ge=0, max_digits=24, decimal_places=12)
    status: Literal["success", "error", "timeout", "infrastructure"] = "success"


def machine(request, scope):
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401)
    return resolve(header[7:], scope)


def access(project, request):
    if request.headers.get("authorization"):
        if machine(request, "ci") != project:
            raise HTTPException(404)
    else:
        authorize(request, project, "engineer")


@router.post("/v1/projects/{project}/experiments")
def create(
    project: str,
    request: Request,
    data: Experiment,
    idempotency_key: Annotated[UUID, Header()],
):
    access(project, request)
    with scoped(project) as db:
        db.execute("select pg_advisory_xact_lock(7,hashtext(%s))", (project,))
        return enqueue(db, data, idempotency_key)


def validate_config(data):
    if data.candidate == data.baseline or data.budget < data.max_per_trial:
        raise HTTPException(422)


def enqueue(db, data, idempotency_key, schedule=None):
    validate_config(data)
    db.execute("select pg_advisory_xact_lock(hashtext(%s))", (str(idempotency_key),))
    config = data.model_dump(mode="json")
    if schedule:
        config["schedule"] = str(schedule)
    existing = db.execute(
        "select id,manifest from experiments where trigger_id=%s",
        (idempotency_key,),
    ).fetchone()
    if existing:
        if any(existing[1][k] != v for k, v in config.items()):
            raise HTTPException(409)
        return {"id": existing[0]}
    snapshot = db.execute(
        "select jsonb_array_length(manifest->'cases') from snapshots where id=%s",
        (data.snapshot,),
    ).fetchone()
    if snapshot and snapshot[0] is None:
        raise HTTPException(410)
    if not snapshot:
        raise HTTPException(404)
    config["evaluator"] = "checks-v1"
    config["gate"] = "paired-v1"
    config["label_revision"] = db.execute(
        "select coalesce(max(revision),0) from prompt_history where label='production'"
    ).fetchone()[0]
    uid = db.execute(
        "insert into experiments(trigger_id,manifest,total) values(%s,%s,%s) returning id",
        (idempotency_key, Jsonb(config), snapshot[0] * 2 * data.repetitions),
    ).fetchone()[0]
    db.execute(
        """insert into trials(experiment,case_id,variant,repetition)
    select %s,i,v,r from generate_series(0,%s) i cross join unnest(array['baseline','candidate']) v cross join generate_series(0,%s) r""",
        (uid, snapshot[0] - 1, data.repetitions - 1),
    )
    return {"id": uid}


def lock(db, uid):
    row = db.execute(
        "select manifest || jsonb_build_object('budget',coalesce(budget_override::text,manifest->>'budget')),state,spent,reserved,total from experiments where id=%s for update",
        (uid,),
    ).fetchone()
    if not row:
        raise HTTPException(404)
    return row


@router.post("/v1/runner/{uid}/claim")
def claim(uid: UUID, request: Request):
    project = machine(request, "runner")
    with scoped(project) as db:
        config, state, spent, reserved, _ = lock(db, uid)
        if state not in ("running", "queued"):
            return {"state": state}
        maximum = Decimal(config["max_per_trial"])
        if spent + reserved + maximum > Decimal(config["budget"]):
            if not reserved:
                db.execute(
                    "update experiments set state='budget_stopped' where id=%s", (uid,)
                )
            return {"state": "waiting" if reserved else "budget_stopped"}
        row = db.execute(
            """with next as (select case_id,variant,repetition from trials where experiment=%s and token is null
           order by case_id,repetition,random() limit 1 for update skip locked)
           update trials t set token=gen_random_uuid(),claimed=now() from next n where t.experiment=%s and
           (t.case_id,t.variant,t.repetition)=(n.case_id,n.variant,n.repetition)
           returning t.token,t.case_id,t.variant,t.repetition""",
            (uid, uid),
        ).fetchone()
        if not row:
            return {"state": "waiting"}
        token, index, variant, rep = row
        db.execute(
            "update experiments set reserved=reserved+%s,state='running' where id=%s",
            (maximum, uid),
        )
        case = db.execute(
            "select manifest->'cases'->%s from snapshots where id=%s",
            (index, config["snapshot"]),
        ).fetchone()[0]
    return {
        "token": token,
        "case": index,
        "input": case["input"],
        "fixture": case.get("tool"),
        "revision": config[variant],
        "repetition": rep,
        "maximum": str(maximum),
    }


@router.post("/v1/runner/{uid}/submit")
def submit(uid: UUID, request: Request, data: Submission):
    with scoped(machine(request, "runner")) as db:
        return record(db, uid, data)


def record(db, uid, data):
    config, state, spent, reserved, total = lock(db, uid)
    row = db.execute(
        "select case_id,result from trials where experiment=%s and token=%s",
        (uid, data.token),
    ).fetchone()
    if not row:
        raise HTTPException(404)
    if row[1]:
        return row[1]
    maximum = Decimal(config["max_per_trial"])
    if data.usd > maximum or state != "running":
        raise HTTPException(409)
    case = db.execute(
        "select manifest->'cases'->%s from snapshots where id=%s",
        (row[0], config["snapshot"]),
    ).fetchone()[0]
    result = evaluate(case, data.output, data.tools)
    if data.status != "success":
        result.update(
            passed=None if data.status == "infrastructure" else False,
            score=None if data.status == "infrastructure" else 0,
            reason=data.status,
        )
    result.update(
        latency_ms=data.latency_ms,
        usd=str(data.usd),
        status=data.status,
        critical_violation=case.get("severity") == "critical"
        and data.status == "success"
        and result["passed"] is False,
    )
    db.execute(
        "update trials set result=%s where experiment=%s and token=%s",
        (Jsonb(result), uid, data.token),
    )
    completed = db.execute(
        "select count(*) from trials where experiment=%s and result is not null",
        (uid,),
    ).fetchone()[0]
    if completed == total:
        state = "completed"
        trials = [
            {"case": i, "variant": v, "repetition": r, **score}
            for i, v, r, score in db.execute(
                "select case_id,variant,repetition,result from trials where experiment=%s",
                (uid,),
            )
        ]
        gate_result = gate(
            trials,
            "candidate",
            total // (2 * config["repetitions"]),
            config["repetitions"],
        )
        report = {"provider": "customer", **config, "gate": gate_result}
        db.execute(
            "insert into runs(id,snapshot,report) values(%s,%s,%s)",
            (str(uid), config["snapshot"], Jsonb(report)),
        )
    elif reserved == maximum and spent + data.usd + maximum > Decimal(config["budget"]):
        state = "budget_stopped"
    db.execute(
        "update experiments set reserved=reserved-%s,spent=spent+%s,state=%s where id=%s",
        (maximum, data.usd, state, uid),
    )
    return result


@router.get("/v1/projects/{project}/experiments/{uid}")
def status(project: str, uid: UUID, request: Request):
    access(project, request)
    with scoped(project) as db:
        config, state, spent, reserved, total = lock(db, uid)
        count = db.execute(
            "select count(*) from trials where experiment=%s and result is not null",
            (uid,),
        ).fetchone()[0]
        report = db.execute(
            "select report->'gate' from runs where id=%s", (str(uid),)
        ).fetchone()
    return {
        "id": uid,
        "manifest": config,
        "total": total,
        "state": state,
        "completed": count,
        "spent": str(spent),
        "reserved": str(reserved),
        "gate": report[0] if report else None,
    }


@router.post("/v1/projects/{project}/experiments/{uid}/cancel")
def cancel(project: str, uid: UUID, request: Request):
    authorize(request, project, "engineer")
    with scoped(project) as db:
        if not db.execute(
            "update experiments set state='canceled' where id=%s and state in ('queued','running','budget_stopped') and reserved=0 returning id",
            (uid,),
        ).fetchone():
            raise HTTPException(409)
    return {"state": "canceled"}


@router.get("/v1/projects/{project}/experiments")
def experiments(project: str, request: Request):
    access(project, request)
    with scoped(project) as db:
        return [
            row[0]
            for row in db.execute(
                """select jsonb_build_object('id',id,'state',state,'created',created,'snapshot',manifest->>'snapshot') from experiments order by created desc limit 100"""
            )
        ]


@router.get("/v1/projects/{project}/experiments/{uid}/results")
def results(project: str, uid: UUID, request: Request):
    access(project, request)
    with scoped(project) as db:
        _, state, _, _, _ = lock(db, uid)
        if state == "invalidated":
            raise HTTPException(410)
        return [
            row[0]
            for row in db.execute(
                """select jsonb_build_object('case',case_id,'variant',variant,'repetition',repetition,'score',result)
        from trials where experiment=%s and result is not null order by (result->>'passed')::boolean,case_id,repetition,variant""",
                (uid,),
            )
        ]


class Budget(BaseModel):
    maximum: Decimal = Field(gt=0, max_digits=24, decimal_places=12)


@router.post("/v1/projects/{project}/experiments/{uid}/resume")
def resume(project: str, uid: UUID, request: Request, approval: Budget):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        config, state, spent, reserved, _ = lock(db, uid)
        if (
            state not in ("budget_stopped", "canceled")
            or reserved
            or approval.maximum < spent + Decimal(config["max_per_trial"])
        ):
            raise HTTPException(409)
        db.execute(
            "update experiments set budget_override=%s,state='queued' where id=%s",
            (approval.maximum, uid),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"approve budget {uid} USD {approval.maximum}"),
        )
    return {"state": "queued"}


class Schedule(Experiment):
    start: AwareDatetime
    interval_hours: int = Field(ge=1, le=8760)


@router.post("/v1/projects/{project}/schedules")
def schedule(project: str, request: Request, data: Schedule):
    actor = authorize(request, project, "admin")
    validate_config(data)
    if data.start <= datetime.now(UTC) or data.start.year > 9997:
        raise HTTPException(422)
    with scoped(project) as db:
        if not db.execute(
            "select 1 from snapshots where id=%s and manifest ? 'cases'",
            (data.snapshot,),
        ).fetchone():
            raise HTTPException(404)
        config = data.model_dump(mode="json", exclude={"start", "interval_hours"})
        uid = db.execute(
            "insert into schedules(config,next_run,interval_hours) values(%s,%s,%s) returning id",
            (Jsonb(config), data.start, data.interval_hours),
        ).fetchone()[0]
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"create schedule {uid}"),
        )
    return {"id": uid}


@router.get("/v1/projects/{project}/schedules")
def schedules(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return [
            row[0]
            for row in db.execute(
                "select to_jsonb(s) from schedules s where enabled order by next_run"
            )
        ]


@router.delete("/v1/projects/{project}/schedules/{uid}")
def disable(project: str, uid: UUID, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        if not db.execute(
            "update schedules set enabled=false where id=%s and enabled returning id",
            (uid,),
        ).fetchone():
            raise HTTPException(404)
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"disable schedule {uid}"),
        )
    return {"enabled": False}


@router.get("/v1/runner/pending")
def pending(request: Request):
    with scoped(machine(request, "runner")) as db:
        return [
            row[0]
            for row in db.execute("""select e.id from experiments e where e.state in ('queued','running')
            and exists(select 1 from trials t where t.experiment=e.id and t.token is null)
            order by e.created limit 50""")
        ]


class Settlement(BaseModel):
    token: UUID
    decision: Literal["not_dispatched", "charged"]
    reference: str = Field(pattern="^[A-Za-z0-9._-]{1,100}$")
    usd: Decimal = Field(ge=0, max_digits=24, decimal_places=12)


@router.get("/v1/projects/{project}/reservations")
def reservations(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        return [
            {"experiment": e, "token": t, "claimed": c, "maximum": m}
            for e, t, c, m in db.execute("""
        select experiment,token,claimed,manifest->>'max_per_trial' from trials join experiments on experiment=id
        where token is not null and result is null and state='running' order by claimed limit 100""")
        ]


@router.post("/v1/projects/{project}/experiments/{uid}/settle")
def settle(project: str, uid: UUID, request: Request, data: Settlement):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        config, state, *_ = lock(db, uid)
        if (
            state != "running"
            or not db.execute(
                "select 1 from trials where experiment=%s and token=%s and result is null",
                (uid, data.token),
            ).fetchone()
        ):
            raise HTTPException(409)
        if data.decision == "not_dispatched":
            if data.usd:
                raise HTTPException(422)
            db.execute(
                "update trials set token=null,claimed=null where experiment=%s and token=%s",
                (uid, data.token),
            )
            db.execute(
                "update experiments set reserved=reserved-%s where id=%s",
                (Decimal(config["max_per_trial"]), uid),
            )
        else:
            record(
                db,
                uid,
                Submission(
                    output=None,
                    tools=None,
                    token=data.token,
                    usd=data.usd,
                    latency_ms=0,
                    status="infrastructure",
                ),
            )
        db.execute(
            "insert into settlements(token,actor,decision,reference) values(%s,%s,%s,%s)",
            (data.token, actor, data.decision, data.reference),
        )
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, f"settle {uid} {data.decision} {data.reference}"),
        )
    return {"settled": True}
