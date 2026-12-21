"""Manage the staff allowlist and Chief recovery on the server."""

import argparse
import re
from datetime import datetime, timedelta
from secrets import token_urlsafe

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.clock import now
from app.db import engine
from app.policy import digest, fallback_role, origin, serialize
from app.tables import Account, Credential, PendingStaff


def allow(db: Session, email: str, role: str, at: datetime) -> None:
    email = email.lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise HTTPException(422, "Invalid email")
    entry = db.get(PendingStaff, email)
    if db.scalar(select(Account).filter_by(email=email)) or (
        entry and entry.expires > at
    ):
        raise HTTPException(409, "Already listed or enrolled")
    if entry is None:
        entry = PendingStaff(email=email)
        db.add(entry)
    entry.role = role
    entry.expires = at + timedelta(days=14)
    db.commit()


def fallback(
    db: Session, target: Account, at: datetime, *, server: bool = False
) -> str:
    fallback_role(target, server=server)
    db.execute(delete(Credential).filter_by(kind="login", account_id=target.id))
    token = token_urlsafe(32)
    db.add(
        Credential(
            kind="login",
            account_id=target.id,
            digest=digest(token),
            expires=at + timedelta(minutes=10),
        )
    )
    db.commit()
    return origin() + "/#login=" + token


def issue(db: Session, action: str, email: str, at: datetime) -> str:
    serialize(db)
    if action == "bootstrap":
        if db.scalar(select(Account)):
            raise HTTPException(409, "Already bootstrapped")
        db.execute(delete(PendingStaff))
        allow(db, email, "Chief", at)
        return "First Chief listed. Sign in with Google at " + origin()
    target = db.scalar(select(Account).filter_by(email=email.lower()))
    if not target:
        raise HTTPException(404, "Unknown account")
    return fallback(db, target, at, server=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["bootstrap", "recover"])
    parser.add_argument("email")
    args = parser.parse_args()
    with Session(engine()) as db:
        try:
            print(issue(db, args.action, args.email, now()))
        except HTTPException as error:
            parser.error(str(error.detail))
