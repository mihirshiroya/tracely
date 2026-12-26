from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from apps.api.access import authorize, scoped

router = APIRouter(prefix="/v1/projects/{project}")


@router.get("/health")
def health(project: str, request: Request):
    authorize(request, project, "admin")
    with scoped(project) as db:
        row = db.execute("""select jsonb_build_object(
        'first_trace_seconds',(select extract(epoch from min(s.created)-p.created) from spans s where s.id=s.trace),
        'recent_traces',(select count(*) from trace_registry where started>now()-interval '7 days'),
        'weekly_comparisons',(select count(*) from experiments where created>now()-interval '7 days'),
        'runner_reservations',(select coalesce(sum(reserved),0) from experiments where state='running'),
        'unscored',(select count(*) from assessments where not result ? 'score'),
        'failed_deliveries',(select count(*) from deliveries where status='failed'),
        'infrastructure_errors',(select count(*) from trials where claimed>now()-interval '7 days' and result->>'status'='infrastructure'),
        'dead_letters',coalesce((select jsonb_agg(batch) from (select batch from jobs where body is not null and attempts>=5 and due<=now() order by created limit 50) d),'[]')
        ) from projects p where p.id=current_setting('app.project')""").fetchone()
        return row[0]


@router.post("/queue/{batch}/replay")
def replay(project: str, batch: UUID, request: Request):
    actor = authorize(request, project, "admin")
    with scoped(project) as db:
        if not db.execute(
            """update jobs set attempts=0,due=now(),lease=null where batch=%s and attempts>=5 and due<=now()
        and body is not null returning batch""",
            (batch,),
        ).fetchone():
            raise HTTPException(409)
        db.execute(
            "insert into audit(actor,action) values(%s,%s)",
            (actor, "replay " + str(batch)),
        )
    return {"queued": True}
