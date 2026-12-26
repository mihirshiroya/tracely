from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Request

from apps.api.access import authorize, scoped
from apps.api.explorer import traces, window

router = APIRouter(prefix="/v1/projects/{project}")


@router.get("/spend")
def spend(
    project: str,
    request: Request,
    dimension: Literal[
        "model", "provider", "prompt", "environment", "workflow"
    ] = "model",
):
    authorize(request, project)
    start, end = window(None, None)
    groups: dict = {}
    for root in traces(project, start, end):
        if root["traffic"] == "demo":
            continue
        for item in [root, *root["spans"]]:
            usage = item.get("usage") or {}
            if not usage and item.get("attempt_usd") is None and item["kind"] != "llm":
                continue
            model = usage.get(
                "model", "unknown" if item["kind"] == "llm" else "external"
            )
            provider = "OpenAI" if model.startswith("gpt-") else model
            name = {
                "model": model,
                "provider": provider,
                "workflow": root["name"],
                "environment": root["traffic"],
                "prompt": item.get("prompt_snapshot")
                or root.get("prompt_snapshot")
                or "unattributed",
            }[dimension]
            totals = groups.setdefault(
                name,
                {
                    "estimated": Decimal(0),
                    "reported": Decimal(0),
                    "fees": Decimal(0),
                    "unpriced": 0,
                    "attempts": 0,
                },
            )
            totals["attempts"] += 1
            amount = item.get("attempt_usd")
            fee = Decimal(item.get("fee_usd") or 0)
            totals["fees"] += fee
            if amount is None:
                totals["unpriced"] += 1
            else:
                totals[
                    "reported"
                    if item.get("price_source") == "reported"
                    else "estimated"
                ] += Decimal(amount) - fee
    with scoped(project) as db:
        amounts = db.execute(
            """select coalesce(sum((result->>'usd')::numeric),0),count(*) from trials
        where result is not null and claimed>=%s and claimed<%s""",
            (start, end),
        ).fetchone()
    return {
        "groups": [
            {
                "name": name,
                **{
                    key: str(v) if isinstance(v, Decimal) else v
                    for key, v in totals.items()
                },
            }
            for name, totals in sorted(groups.items())
        ],
        "runner_usd": str(amounts[0]),
        "runner_trials": amounts[1],
    }
