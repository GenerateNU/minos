import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app import auth, live, policy, rooms
from app.sessions import guest
from app.sessions import router as sessions_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    # Uvicorn closes sockets first on SIGTERM. Save live work before exiting.
    await run_in_threadpool(lambda: rooms.hub.close())


app = FastAPI(
    title="Minos API",
    lifespan=lifespan,
    dependencies=[Depends(policy.write_origin)],
    # FastAPI also hides Swagger and ReDoc when the schema URL is disabled.
    openapi_url="/openapi.json" if os.getenv("MINOS_ENV") == "local" else None,
)
app.include_router(sessions_router)
app.include_router(auth.router)
app.include_router(guest)
app.include_router(live.router)


class HideCallback(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/auth/google/callback" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(HideCallback())


@app.middleware("http")
async def private(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
    """Report bad input by field and reason, without echoing what was sent.

    FastAPI's default 422 repeats the input, which could be candidate text.

    Returns:
        A 422 with the location, message and type of each problem.
    """
    problems = [
        {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]}
        for e in error.errors()
    ]
    return JSONResponse({"detail": problems}, status_code=422)


class Health(BaseModel):
    status: Literal["ok"]


@app.get("/health")
def health() -> Health:
    return Health(status="ok")
