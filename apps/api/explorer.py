from fastapi import APIRouter, HTTPException, Request

from apps.api.access import authorize, scoped
from packages.domain.metrics import cost, summarize

router = APIRouter()


def traces(project):
    with scoped(project) as db:
        result = []
        if project == "demo":
            data = db.execute(
                "select payload from demo where name='refund'"
            ).fetchone()[0]
            result.append(
                {
                    "id": "refund",
                    "name": "Refund request",
                    "status": "success",
                    "duration_ms": 510,
                    "traffic": "demo",
                    "usd": str(cost(**data["usage"])),
                    "spans": [
                        {
                            "name": s["name"],
                            "kind": "tool" if s["name"] == "order" else "retrieval",
                            "offset_ms": s["start"],
                            "duration_ms": s["end"] - s["start"],
                            "status": s["status"],
                        }
                        for s in data["spans"]
                    ],
                }
            )
        for (
            root,
            children,
        ) in db.execute("""with roots as (select trace,data,created from spans where data->>'parent' is null order by created desc limit 100)
        select r.data,jsonb_agg(s.data order by (s.data->>'offset_ms')::bigint) filter(where s.id<>r.trace)
        from roots r join spans s using(trace) group by r.data,r.created order by r.created desc"""):
            result.append({**root, "traffic": "development", "spans": children or []})
        return result


@router.get("/v1/projects/{project}/traces")
def listing(project: str, request: Request):
    authorize(request, project)
    return traces(project)


@router.get("/v1/projects/{project}/traces/{uid}")
def detail(project: str, uid: str, request: Request):
    authorize(request, project)
    for t in traces(project):
        if t["id"] == uid:
            return t
    raise HTTPException(404)


@router.get("/v1/projects/{project}/metrics")
def metrics(project: str, request: Request):
    authorize(request, project)
    rows = traces(project)
    return {
        scope: summarize([r for r in rows if r["traffic"] == scope])
        for scope in ("demo", "development")
    }
