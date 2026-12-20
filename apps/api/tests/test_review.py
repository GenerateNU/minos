"""Review checks against all registered routes, including hidden endpoints."""
# ruff: noqa: F811

from http.cookies import SimpleCookie
from uuid import UUID

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth import EMAIL, allowlist, finish, start
from test_sessions import (
    TEMPLATE_ID,
    Clock,
    client,  # noqa: F401
    clock,  # noqa: F401
    db,  # noqa: F401
    fill_everything,
    new_cycle,
    new_session,
)

from app.auth import login
from app.main import app
from app.tables import Account, EventRecord, InterviewSessionRecord


def routes() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if route.path
        for method in route.methods or ()
    }


def path_for(path: str, sid: str) -> str:
    return path.format(
        cycle_id=sid,
        session_id=sid,
        criterion_id="visitor-needs",
        red_flag_id="unlabeled-loan",
        section_id="orientation",
        index=0,
    )


def interviewer(client: TestClient, db: Session, clock: Clock) -> str:
    user = Account(email=EMAIL, subject="other", role="Interviewer")
    db.add(user)
    db.flush()
    token = login(db, user, clock())
    uid = str(user.id)
    db.commit()
    client.cookies.clear()
    client.cookies.set("minos", token)
    return uid


def test_chief_actions_preserve_owner(
    client: TestClient, db: Session, clock: Clock
) -> None:
    chief = client.get("/auth/me").json()["id"]
    cookie = str(client.cookies.get("minos"))
    cycle = new_cycle(client)
    owner = interviewer(client, db, clock)
    sid = new_session(client, cycle)
    fill_everything(client, sid)
    assert client.post(f"/sessions/{sid}/submit").status_code == 200
    client.cookies.clear()
    client.cookies.set("minos", cookie)
    assert client.get("/sessions").json()[0]["needs_decision"]
    for method, action, body, event in [
        (
            "PUT",
            "decision",
            {"decision": "strong", "rationale": "Clear evidence"},
            "decision_recorded",
        ),
        ("POST", "unlock", None, "score_unlocked"),
    ]:
        result = client.request(method, f"/sessions/{sid}/{action}", json=body)
        assert result.status_code == 200
        row = db.execute(
            select(EventRecord.actor_id, InterviewSessionRecord.interviewer_id)
            .join(
                InterviewSessionRecord,
                InterviewSessionRecord.id == EventRecord.session_id,
            )
            .where(EventRecord.type == event, EventRecord.session_id == UUID(sid))
        ).one()
        assert row == (UUID(chief), UUID(owner))
        assert not client.get("/sessions").json()[0]["needs_decision"]


def test_all_session_routes(client: TestClient, db: Session, clock: Clock) -> None:
    cycle = new_cycle(client)
    foreign = new_session(client, cycle)
    uid = interviewer(client, db, clock)
    endpoints = {
        (method, path) for method, path in routes() if path.startswith("/sessions")
    }
    endpoints.remove(("POST", "/sessions"))
    endpoints.remove(("GET", "/sessions"))
    assert client.get("/sessions").json() == []
    assert client.put(f"/cycles/{cycle}/active").status_code == 403
    body = {
        "cycle_id": cycle,
        "template_id": TEMPLATE_ID,
        "template_version": 1,
        "format": "75",
        "candidate_name": "Demo",
    }
    forged = client.post("/sessions", json={**body, "interviewer_id": str(UUID(int=1))})
    assert forged.status_code == 422
    own = new_session(client, cycle)
    assert db.scalar(
        select(InterviewSessionRecord.interviewer_id).filter_by(id=UUID(own))
    ) == UUID(uid)
    rows = client.get("/sessions").json()
    assert [row["id"] for row in rows] == [own]
    assert set(rows[0]) == {
        "id",
        "candidate_name",
        "interviewer_email",
        "cycle_id",
        "status",
        "needs_decision",
    }
    assert endpoints
    for method, path in sorted(endpoints):
        assert "{session_id}" in path, f"Add a visibility check for {path}"
        response = client.request(method, path_for(path, foreign), json={})
        assert response.status_code == 404, (method, path)
        assert response.json() == {"detail": "No such session"}


@pytest.mark.parametrize("origin", [None, "null", "https://other.example"])
def test_all_mutations_require_origin(client: TestClient, origin: str | None) -> None:
    sid = new_session(client)
    del client.headers["origin"]
    if origin is not None:
        client.headers["origin"] = origin
    writes = {
        (method, path)
        for method, path in routes()
        if method not in {"GET", "HEAD", "OPTIONS"}
    }
    assert ("POST", "/auth/logout") in writes
    for method, path in sorted(writes):
        result = client.request(method, path_for(path, sid), json={})
        assert result.status_code == 403, (method, path)
        assert result.json() == {"detail": "Invalid origin"}, (method, path)


def test_untrusted_hosts(client: TestClient) -> None:
    client.headers.update(
        {"Host": "wrong.example", "X-Forwarded-Host": "elsewhere.example"}
    )
    allowlist(client)
    assert finish(client, start(client))
    failed = client.get("/auth/google/callback", follow_redirects=False)
    assert failed.headers["location"] == "http://localhost:3000/?signin=failed"


def test_https_logout(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    allowlist(client)
    client.cookies.clear()
    site = "https://minos.example"
    monkeypatch.setenv("APP_ORIGIN", site)
    with TestClient(app, base_url=site, headers={"Origin": site}) as browser:
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit

        begin = browser.post("/auth/google")
        assert "secure" in begin.headers["set-cookie"].lower()
        state = parse_qs(urlsplit(str(begin.json()["url"])).query)["state"][0]
        with patch("app.auth.exchange", return_value=("other", EMAIL)):
            result = browser.get(
                "/auth/google/callback",
                params={"state": state, "code": "sample"},
                follow_redirects=False,
            )
        assert browser.get("/auth/me").status_code == 200
        logout = browser.post("/auth/logout")
        assert logout.status_code == 200
        for response, age in [(result, "43200"), (logout, "0")]:
            raw = next(
                v
                for v in response.headers.get_list("set-cookie")
                if v.startswith("minos=")
            )
            cookie = SimpleCookie(raw)["minos"]
            assert cookie["max-age"] == age
            assert cookie["path"] == "/" and not cookie["domain"]
            assert cookie["httponly"] and cookie["secure"]
            assert cookie["samesite"].lower() == "lax"
        assert "minos" not in browser.cookies


@pytest.mark.parametrize("active", [True, False])
def test_existing_allowlist(client: TestClient, db: Session, active: bool) -> None:
    user = Account(email=EMAIL, subject="original", role="Interviewer", active=active)
    db.add(user)
    db.commit()
    uid = user.id
    for email in [EMAIL, EMAIL.upper(), "Jerome@Example.Org"]:
        result = client.post("/auth/allowlist", json={"email": email, "role": "Chief"})
        assert result.status_code == 409
        db.refresh(user)
        assert (user.id, user.email, user.subject, user.role, user.active) == (
            uid,
            EMAIL,
            "original",
            "Interviewer",
            active,
        )


def test_schema_private_by_default(client: TestClient) -> None:
    client.cookies.clear()
    for path in ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]:
        assert client.get(path).status_code == 404, path
    assert "/sessions" in app.openapi()["paths"]


def test_cycle_visibility(client: TestClient, db: Session, clock: Clock) -> None:
    chief = str(client.cookies.get("minos"))
    a, b = new_cycle(client, "First"), new_cycle(client, "Second")
    assert [c["id"] for c in client.get("/cycles").json() if c["active"]] == [a]
    interviewer(client, db, clock)
    old = new_session(client, a)
    recent = new_session(client, b)
    assert {r["id"] for r in client.get("/sessions").json()} == {old, recent}
    client.cookies.clear()
    client.cookies.set("minos", chief)
    assert [r["id"] for r in client.get("/sessions").json()] == [old]
    assert client.put(f"/cycles/{b}/active").status_code == 200
    assert [c["id"] for c in client.get("/cycles").json() if c["active"]] == [b]
    assert [r["id"] for r in client.get("/sessions").json()] == [recent]
    assert client.get(f"/sessions/{old}").status_code == 200
