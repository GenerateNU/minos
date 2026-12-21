"""Playwright only. Substitute the Google exchange on a local test database."""

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import auth
from app.db import database_url, engine
from app.main import app as app
from app.tables import Account

url = make_url(database_url())
if url.host not in {"localhost", "127.0.0.1"} or not (url.database or "").endswith(
    "_e2e"
):
    raise RuntimeError("Requires a local E2E database")


def fake_exchange(code: str, verifier: str, nonce: str) -> tuple[str, str]:
    return code, code


auth.exchange = fake_exchange

with Session(engine()) as db:
    db.add(
        Account(email="chief@example.org", subject="chief@example.org", role="Chief")
    )
    db.commit()
