import os
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.sessions import router as sessions_router

app = FastAPI(title="Minos API")
app.include_router(sessions_router)

# The web app's origins. Local default until hosting is decided (see ROADMAP).
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get(
        "WEB_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(","),
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["content-type"],
)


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
