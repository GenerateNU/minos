"""Issue bootstrap invitations and Chief recovery links on the server."""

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
from app.tables import Account, Credential


def invite(db: Session, email: str, role: str, at: datetime) -> str:
    email = email.lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise HTTPException(422, "Invalid email")
    if db.scalar(select(Account).filter_by(email=email)):
        raise HTTPException(409, "Already enrolled")
    db.execute(delete(Credential).filter_by(kind="invite", email=email))
    token = token_urlsafe(32)
    db.add(
        Credential(
            kind="invite",
            digest=digest(token),
            email=email,
            role=role,
            expires=at + timedelta(hours=48),
        )
    )
    db.commit()
    return origin() + "/#invite=" + token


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
        db.execute(delete(Credential).filter_by(kind="invite"))
        return invite(db, email, "Chief", at)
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
