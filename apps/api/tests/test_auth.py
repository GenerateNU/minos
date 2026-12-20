# ruff: noqa: F811
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_sessions import TEMPLATE_ID, Clock, client, clock, db, new_cycle, new_session  # noqa: F401

from app import auth
from app.accounts import issue

EMAIL = "jerome@example.org"


def allowlist(c: TestClient) -> None:
    r = c.post(
        "/auth/allowlist", json={"email": "Jerome@example.org", "role": "Interviewer"}
    )
    assert r.status_code == 200
    assert r.json() is None


def start(c: TestClient) -> str:
    r = c.post("/auth/google")
    q = parse_qs(urlsplit(str(r.json()["url"])).query)
    assert q["code_challenge_method"] == ["S256"]
    assert q["nonce"] and q["redirect_uri"] == [
        "http://localhost:3000/api/auth/google/callback"
    ]
    return "/auth/google/callback?code=sample&state=" + q["state"][0]


def finish(c: TestClient, path: str, email: str = EMAIL, sub: str = "abc") -> bool:
    from unittest.mock import patch

    with patch.object(auth, "exchange", return_value=(sub, email)):
        r = c.get(path, follow_redirects=False)
    return r.is_redirect and r.headers["location"] == "http://localhost:3000/"


@pytest.mark.parametrize(
    "wrong",
    [
        "je.rome@example.org",
        "jerome+x@example.org",
        " jerome@example.org",
        "other@example.org",
    ],
)
def test_binding(client: TestClient, wrong: str) -> None:
    allowlist(client)
    client.cookies.clear()
    assert not finish(client, start(client), wrong)
    assert client.get("/cycles").status_code == 401
    assert finish(client, start(client))
    assert client.get("/auth/me").json()["role"] == "Interviewer"
    client.cookies.clear()
    assert not finish(client, start(client), sub="other")
    assert finish(client, start(client), "changed@example.org")


def test_browser_state(client: TestClient, clock: Clock) -> None:
    allowlist(client)
    client.cookies.clear()
    path = start(client)
    assert not finish(client, path + "x")
    path = start(client)
    client.cookies.clear()
    assert not finish(client, path)
    path = start(client)
    clock.advance(601)
    assert not finish(client, path)
    path = start(client)
    assert finish(client, path)
    assert not finish(client, path)
    clock.advance(43201)
    assert client.get("/templates").status_code == 401


def test_verified_non_gmail_before_deadline(client: TestClient, clock: Clock) -> None:
    allowlist(client)
    clock.advance(14 * 86400 - 1)
    assert finish(client, start(client), "JEROME@example.org")
    clock.advance(2)
    assert client.get("/auth/me").json()["role"] == "Interviewer"


def test_expired_entry_requires_fresh_approval(
    client: TestClient, clock: Clock
) -> None:
    allowlist(client)
    clock.advance(14 * 86400 - 1)
    path = start(client)
    clock.advance(1)
    assert not finish(client, path)
    assert client.get("/auth/me").status_code == 401
    assert finish(client, start(client), "chief@example.org", sub="chief")
    (expired,) = client.post("/auth/staff").json()["pending"]
    assert datetime.fromisoformat(expired["expires"]) == clock()
    assert (
        client.post(
            "/auth/allowlist", json={"email": EMAIL.upper(), "role": "Chief"}
        ).status_code
        == 200
    )
    (renewed,) = client.post("/auth/staff").json()["pending"]
    assert datetime.fromisoformat(renewed["expires"]) == clock() + timedelta(days=14)
    assert finish(client, start(client))
    assert client.get("/auth/me").json()["role"] == "Chief"


@pytest.mark.parametrize("action", ["disable", "demote"])
def test_last_chief(client: TestClient, action: str) -> None:
    uid = client.get("/auth/me").json()["id"]
    assert client.post("/auth/" + action, json={"id": uid}).status_code == 409
    assert client.post("/auth/fallback", json={"id": uid}).status_code == 403


def test_chief_recovery(client: TestClient, db: Session, clock: Clock) -> None:
    with pytest.raises(HTTPException):
        issue(db, "bootstrap", EMAIL, clock())

    def link() -> dict[str, str]:
        return {
            "token": issue(db, "recover", "chief@example.org", clock()).split(
                "#login="
            )[1]
        }

    a, b = link(), link()
    client.cookies.clear()
    assert client.post("/auth/redeem", json=a).status_code == 400
    clock.advance(601)
    assert client.post("/auth/redeem", json=b).status_code == 400
    c = link()
    r = client.post("/auth/redeem", json=c)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "domain=" not in cookie
    assert client.get("/auth/me").json()["role"] == "Chief"
    assert client.post("/auth/redeem", json=c).status_code == 400
    saved = str(client.cookies.get("minos"))
    assert (
        client.post(
            "/auth/logout", headers={"origin": "https://other.example"}
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200
    client.cookies.set("minos", saved)
    assert client.get("/cycles").status_code == 401


def test_isolation(client: TestClient, db: Session, clock: Clock) -> None:
    cycle = new_cycle(client)
    sid = new_session(client, cycle)
    prefix = "/sessions/" + sid
    chief = str(client.cookies.get("minos"))
    allowlist(client)
    client.cookies.clear()
    assert client.get(prefix + "/candidate").status_code == 401
    assert finish(client, start(client))
    uid = client.get("/auth/me").json()["id"]
    for suffix in ["", "/candidate"]:
        assert client.get(prefix + suffix).status_code == 404
    for path in [
        "notes/orientation",
        "scores/visitor-needs",
        "recording",
        "strengths",
        "current",
        "decision",
        "red-flags/a",
        "hints/a/0",
    ]:
        assert client.put(prefix + "/" + path, json={}).status_code == 404
    for path in ["submit", "unlock"]:
        assert client.post(prefix + "/" + path).status_code == 404
    for path in [
        "cycles",
        "auth/allowlist",
        "auth/fallback",
        "auth/disable",
        "auth/demote",
        "auth/staff",
    ]:
        assert client.post("/" + path, json={}).status_code == 403
    own = new_session(client, cycle)
    assert client.post("/sessions/" + own + "/unlock").status_code == 403
    assert client.put("/sessions/" + own + "/decision", json={}).status_code == 403
    assert (
        client.post(
            "/sessions",
            json={
                "cycle_id": cycle,
                "candidate_name": "X",
                "template_id": TEMPLATE_ID,
                "template_version": 1,
                "format": "75",
                "interviewer_id": uid,
            },
        ).status_code
        == 422
    )
    client.cookies.clear()
    client.cookies.set("minos", chief)
    assert client.get("/sessions/" + own).status_code == 200
    assert (
        client.put("/sessions/" + own + "/strengths", json={"text": "x"}).status_code
        == 403
    )
    token = (
        client.post("/auth/fallback", json={"id": uid})
        .json()["url"]
        .split("#login=")[1]
    )
    assert client.post("/auth/disable", json={"id": uid}).status_code == 200
    assert client.post("/auth/redeem", json={"token": token}).status_code == 400
    assert not finish(client, start(client))


@pytest.mark.parametrize(
    "field,value",
    [
        ("iss", "evil"),
        ("aud", "other"),
        ("nonce", "bad"),
        ("email_verified", False),
        ("exp", 1),
        ("sub", ""),
    ],
)
def test_claims(field: str, value: Any) -> None:
    import time

    claims = {
        "iss": "https://accounts.google.com",
        "aud": "test-client",
        "sub": "abc",
        "exp": int(time.time()) + 300,
        "iat": int(time.time()),
        "nonce": "expected",
        "email_verified": True,
        "email": EMAIL,
    }
    assert auth.identity(claims, "expected") == ("abc", EMAIL)
    with pytest.raises(ValueError):
        auth.identity({**claims, field: value}, "expected")


def test_bootstrap(db: Session, clock: Clock) -> None:
    issue(db, "bootstrap", EMAIL, clock())
    issue(db, "bootstrap", "other@example.org", clock())
    from test_sessions import request_db

    from app.clock import now
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = request_db(db)
    app.dependency_overrides[now] = clock
    try:
        c = TestClient(app, headers={"Origin": "http://localhost:3000"})
        assert not finish(c, start(c))
        assert finish(c, start(c), "other@example.org")
        assert c.get("/auth/me").json()["role"] == "Chief"
    finally:
        app.dependency_overrides.clear()


def test_remove_before_callback(client: TestClient, clock: Clock) -> None:
    allowlist(client)
    pending = client.post("/auth/staff").json()["pending"]
    assert len(pending) == 1
    assert pending[0]["email"] == EMAIL and pending[0]["role"] == "Interviewer"
    assert datetime.fromisoformat(pending[0]["expires"]) == clock() + timedelta(days=14)
    path = start(client)
    assert client.post("/auth/revoke", json={"email": EMAIL}).status_code == 200
    assert not finish(client, path)
    allowlist(client)
    assert finish(client, start(client))
    assert client.post("/auth/revoke", json={"email": EMAIL}).status_code == 403


def test_enrollment_before_remove_keeps_session_and_outage_link(
    client: TestClient,
) -> None:
    allowlist(client)
    chief = str(client.cookies.get("minos"))
    client.cookies.clear()
    assert finish(client, start(client))
    staff = client.get("/auth/me").json()
    login = str(client.cookies.get("minos"))
    client.cookies.clear()
    client.cookies.set("minos", chief)
    url = client.post("/auth/fallback", json={"id": staff["id"]}).json()["url"]
    response = client.post("/auth/revoke", json={"email": EMAIL.upper()})
    assert response.status_code == 409
    assert response.json()["detail"] == "Already enrolled — use Disable instead."
    client.cookies.clear()
    client.cookies.set("minos", login)
    assert client.get("/auth/me").json() == staff
    client.cookies.clear()
    assert (
        client.post("/auth/redeem", json={"token": url.split("#login=")[1]}).status_code
        == 200
    )
    assert client.get("/auth/me").json() == staff


def test_enroll_once(client: TestClient) -> None:
    chief = str(client.cookies.get("minos"))
    client.cookies.clear()
    assert not finish(client, start(client))
    client.cookies.set("minos", chief)
    allowlist(client)
    assert (
        client.post(
            "/auth/allowlist", json={"email": EMAIL, "role": "Chief"}
        ).status_code
        == 409
    )
    client.cookies.clear()
    assert finish(client, start(client))
    first = client.get("/auth/me").json()
    assert first["role"] == "Interviewer"
    client.cookies.clear()
    client.cookies.set("minos", chief)
    assert client.post("/auth/staff").json()["pending"] == []
    assert (
        client.post(
            "/auth/allowlist", json={"email": EMAIL, "role": "Chief"}
        ).status_code
        == 409
    )
    client.cookies.clear()
    assert not finish(client, start(client), sub="imposter")
    assert finish(client, start(client))
    assert client.get("/auth/me").json() == first


def test_subject_cannot_claim_pending_role(client: TestClient, db: Session) -> None:
    assert (
        client.post(
            "/auth/allowlist", json={"email": EMAIL, "role": "Chief"}
        ).status_code
        == 200
    )
    from app.tables import Account

    db.add(Account(email="other@example.org", subject="known", role="Interviewer"))
    db.commit()
    client.cookies.clear()
    assert finish(client, start(client), sub="known")
    account = client.get("/auth/me").json()
    assert account["email"] == "other@example.org"
    assert account["role"] == "Interviewer"
