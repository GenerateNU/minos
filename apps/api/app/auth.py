"""Browser login, enrollment and staff management."""

import os
import time
import uuid
from datetime import datetime, timedelta
from secrets import token_urlsafe
from typing import Any, Literal

import httpx
from authlib.integrations.httpx_client import OAuth2Client, OAuthError  # type: ignore[import-untyped]
from authlib.integrations.httpx_client._compat import httpx2 as token_http  # type: ignore[import-untyped]
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import accounts, policy, rooms
from app.policy import Db, Now, User, digest, origin, serialize
from app.tables import Account, Attempt, Credential, PendingStaff

router = APIRouter(prefix="/auth")
admin = APIRouter(dependencies=[Depends(policy.staff_change)])


class Person(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    role: str


class Entry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    email: str
    role: Literal["Interviewer", "Chief"]


class Target(BaseModel):
    id: uuid.UUID


class Token(BaseModel):
    token: str


class Link(BaseModel):
    url: str


def login(db: Session, user: Account, at: datetime) -> str:
    raw = token_urlsafe(32)
    db.add(
        Credential(
            kind="session",
            digest=digest(raw),
            account_id=user.id,
            expires=at + timedelta(hours=12),
        )
    )
    return raw


def cookie(response: Response, name: str, value: str, seconds: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=seconds,
        httponly=True,
        samesite="lax",
        secure=not origin().startswith(("http://localhost:", "http://127.0.0.1:")),
    )


def signed_in(
    db: Session, user: Account, at: datetime, response: Response, request: Request
) -> None:
    db.execute(
        delete(Credential).filter_by(
            kind="session", digest=digest(request.cookies.get("minos", ""))
        )
    )
    cookie(response, "minos", login(db, user, at), 43200)
    db.commit()


@router.get("/me")
def me(user: User) -> Person:
    return Person.model_validate(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Db) -> None:
    login = digest(request.cookies.get("minos", ""))
    db.execute(delete(Credential).filter_by(kind="session", digest=login))
    db.commit()
    rooms.hub.changed(credential=login)
    cookie(response, "minos", "", 0)


@router.post("/redeem")
def redeem(body: Token, request: Request, response: Response, db: Db, at: Now) -> None:
    serialize(db)
    uid = db.scalar(
        delete(Credential)
        .filter_by(kind="login", digest=digest(body.token))
        .where(Credential.expires > at)
        .returning(Credential.account_id)
    )
    user = db.get(Account, uid) if uid else None
    if not user or not user.active:
        raise HTTPException(400, "Request a new link")
    signed_in(db, user, at, response, request)


def google() -> OAuth2Client:
    return OAuth2Client(
        os.environ["GOOGLE_CLIENT_ID"],
        os.environ["GOOGLE_CLIENT_SECRET"],
        redirect_uri=origin() + "/api/auth/google/callback",
        scope="openid email",
        token_endpoint_auth_method="client_secret_post",
        code_challenge_method="S256",
        timeout=8,
    )


@router.post("/google")
def begin(response: Response, db: Db, at: Now) -> Link:
    browser = token_urlsafe(32)
    attempt = Attempt(
        state=token_urlsafe(32),
        browser=digest(browser),
        nonce=token_urlsafe(32),
        verifier=token_urlsafe(48),
        expires=at + timedelta(minutes=10),
    )
    with google() as client:
        url, _ = client.create_authorization_url(
            "https://accounts.google.com/o/oauth2/v2/auth",
            state=attempt.state,
            nonce=attempt.nonce,
            code_verifier=attempt.verifier,
            prompt="select_account",
        )
    db.execute(delete(Attempt).where(Attempt.expires <= at))
    db.execute(delete(Credential).where(Credential.expires <= at))
    db.add(attempt)
    db.commit()
    cookie(response, "attempt", browser, 600)
    return Link(url=url)


def identity(claims: dict[str, Any], nonce: str) -> tuple[str, str]:
    sub, email = claims.get("sub"), claims.get("email")
    client = os.environ["GOOGLE_CLIENT_ID"]
    if (
        claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com")
        or claims.get("aud") != client
        or claims.get("azp", client) != client
        or claims.get("nonce") != nonce
        or claims.get("email_verified") is not True
        or not isinstance(sub, str)
        or not sub
        or not isinstance(email, str)
        or not email
        or not isinstance(claims.get("exp"), int)
        or claims["exp"] <= time.time()
        or not isinstance(claims.get("iat"), int)
        or claims["iat"] > time.time() + 60
    ):
        raise ValueError("Invalid identity")
    return sub, email


def exchange(code: str, verifier: str, nonce: str) -> tuple[str, str]:
    with google() as client:
        token = client.fetch_token(
            "https://oauth2.googleapis.com/token",
            code=code,
            code_verifier=verifier,
            grant_type="authorization_code",
        )
    response = httpx.get("https://www.googleapis.com/oauth2/v3/certs", timeout=8)
    response.raise_for_status()
    keys = KeySet.import_key_set(response.json())
    verified = jwt.decode(token["id_token"], keys, algorithms=["RS256"])
    return identity(verified.claims, nonce)


@router.get("/google/callback")
def callback(
    request: Request, db: Db, at: Now, state: str = "", code: str = ""
) -> RedirectResponse:
    failed = RedirectResponse(origin() + "/?signin=failed", 303)
    attempt = db.scalar(
        delete(Attempt)
        .where(
            Attempt.state == state,
            Attempt.browser == digest(request.cookies.get("attempt", "")),
            Attempt.expires > at,
        )
        .returning(Attempt)
    )
    if not attempt:
        return failed
    db.expunge(attempt)
    db.commit()
    if not code:
        return failed
    try:
        sub, email = exchange(code, attempt.verifier, attempt.nonce)
    # Authlib selects HTTPX2 when installed. The key lookup always uses HTTPX.
    except (
        OAuthError,
        token_http.HTTPError,
        httpx.HTTPError,
        ValueError,
        KeyError,
        JoseError,
    ):
        return failed
    serialize(db)
    user = db.scalar(select(Account).filter_by(subject=sub))
    if user is None:
        entry = db.get(PendingStaff, email.lower())
        if (
            not entry
            or entry.expires <= at
            or db.scalar(select(Account).filter_by(email=entry.email))
        ):
            return failed
        user = Account(subject=sub, email=entry.email, role=entry.role)
        db.delete(entry)
        db.add(user)
        db.flush()
    if not user.active:
        return failed
    success = RedirectResponse(origin() + "/", 303)
    cookie(success, "attempt", "", 0)
    signed_in(db, user, at, success, request)
    return success


@admin.post("/allowlist")
def add_entry(body: Entry, db: Db, at: Now) -> None:
    accounts.allow(db, body.email, body.role, at)


def target(db: Session, body: Target) -> Account:
    user = db.get(Account, body.id)
    if not user or not user.active:
        raise HTTPException(404, "Unknown account")
    return user


@admin.post("/fallback")
def fallback(body: Target, db: Db, at: Now) -> Link:
    return Link(url=accounts.fallback(db, target(db, body), at))


class PendingEntry(Entry):
    expires: datetime


class Staff(BaseModel):
    people: list[Person]
    pending: list[PendingEntry]


class Address(BaseModel):
    email: str


@admin.post("/revoke")
def revoke(body: Address, db: Db) -> None:
    email = body.email.lower()
    if db.scalar(select(Account).filter_by(email=email)):
        raise HTTPException(409, "Already enrolled — use Disable instead.")
    db.execute(delete(PendingStaff).filter_by(email=email))
    db.commit()


@admin.post("/revoke-link")
def revoke_link(body: Address, db: Db) -> None:
    email = body.email.lower()
    db.execute(
        delete(Credential).where(
            Credential.kind == "login",
            Credential.account_id.in_(select(Account.id).filter_by(email=email)),
        )
    )
    db.commit()


@admin.post("/staff")
def staff(db: Db) -> Staff:
    people = [
        Person.model_validate(u)
        for u in db.scalars(
            select(Account).where(Account.active).order_by(Account.email)
        )
    ]
    pending = db.scalars(select(PendingStaff).order_by(PendingStaff.email))
    return Staff(
        people=people, pending=[PendingEntry.model_validate(e) for e in pending]
    )


def change(db: Session, body: Target, disable: bool) -> None:
    user = target(db, body)
    policy.can_remove(db, user)
    if disable:
        user.active = False
    else:
        user.role = "Interviewer"
    db.execute(delete(Credential).filter_by(account_id=user.id))
    policy.invalidate_owned_links(db, user.id)
    db.commit()
    rooms.hub.changed(account=user.id)


@admin.post("/disable")
def disable(body: Target, db: Db) -> None:
    change(db, body, True)


@admin.post("/demote")
def demote(body: Target, db: Db) -> None:
    change(db, body, False)


router.include_router(admin)
