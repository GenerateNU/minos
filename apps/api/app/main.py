from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from app.spike_whiteboard import router as spike_router

app = FastAPI(title="Minos API")
app.include_router(spike_router)


class Health(BaseModel):
    status: Literal["ok"]


@app.get("/health")
def health() -> Health:
    return Health(status="ok")
