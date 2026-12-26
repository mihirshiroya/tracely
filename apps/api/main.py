import json
import logging
import os
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as HTTPError

from apps.api.access import close_pool, router
from apps.api.accounting import router as accounting
from apps.api.author import router as author
from apps.api.experiments import router as experiments
from apps.api.explorer import router as explorer
from apps.api.identity import router as auth
from apps.api.ingest import router as ingest_router
from apps.api.lab import router as lab
from apps.api.privacy import router as privacy
from apps.api.publication import router as publication
from apps.api.spend import router as spend
from apps.api.telemetry import router as telemetry
from packages.db.session import engine, transaction


@asynccontextmanager
async def lifespan(app: FastAPI):
    database = engine()
    app.state.database = database
    try:
        yield
    finally:
        close_pool()
        await database.dispose()
        del app.state.database


log = logging.getLogger("uvicorn.error")
app = FastAPI(lifespan=lifespan)
app.include_router(accounting)
app.include_router(telemetry)
app.include_router(publication)
app.include_router(spend)


def failure(request: Request, status: int):
    return JSONResponse(
        {"error": f"http_{status}", "request_id": request.state.id}, status_code=status
    )


@app.middleware("http")
async def identify(request: Request, call_next):
    start = time.monotonic()
    request.state.id = uuid4().hex
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - never expose internal details
        response = failure(request, 500)
    response.headers["x-request-id"] = request.state.id
    if os.getenv("TRACELY_PLATFORM_LOGS") == "1":
        log.info(
            "%s",
            json.dumps(
                {
                    "event": "http",
                    "route": getattr(request.scope.get("route"), "path", "unmatched"),
                    "status": response.status_code,
                    "elapsed_ms": round(1000 * (time.monotonic() - start), 2),
                }
            ),
        )
    return response


@app.exception_handler(HTTPError)
async def error(request: Request, exc: HTTPError):
    return failure(request, exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return failure(request, 422)


@app.get("/live")
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    try:
        async with transaction(
            getattr(app.state, "database", None) or engine(False)
        ) as db:
            await db.exec_driver_sql("select 1 from demo limit 1")
            await db.exec_driver_sql("select 1 from trace_registry limit 1")
    except SQLAlchemyError:
        raise HTTPException(503)
    return {"status": "ready"}


app.include_router(router)
app.include_router(ingest_router)
app.include_router(explorer)
app.include_router(lab)
app.include_router(author)
app.include_router(experiments)
app.include_router(auth)
app.include_router(privacy)
