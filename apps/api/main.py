import os
from uuid import uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as HTTPError

from apps.api.access import router
from apps.api.author import router as author
from apps.api.experiments import router as experiments
from apps.api.explorer import router as explorer
from apps.api.ingest import router as ingest_router
from apps.api.lab import router as lab

app = FastAPI()


def failure(request: Request, status: int):
    return JSONResponse(
        {"error": f"http_{status}", "request_id": request.state.id}, status_code=status
    )


@app.middleware("http")
async def identify(request: Request, call_next):
    request.state.id = uuid4().hex
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - never expose internal details
        response = failure(request, 500)
    response.headers["x-request-id"] = request.state.id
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
def ready() -> dict[str, str]:
    try:
        with psycopg.connect(os.environ["APP_URL"], connect_timeout=3) as db:
            db.execute("select 1 from demo limit 1")
    except psycopg.Error:
        raise HTTPException(503)
    return {"status": "ready"}


app.include_router(router)
app.include_router(ingest_router)
app.include_router(explorer)
app.include_router(lab)
app.include_router(author)
app.include_router(experiments)
