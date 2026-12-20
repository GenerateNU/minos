"""Exercise staff access and the Google client without contacting Google."""
# ruff: noqa: F811

import json
import time
from base64 import urlsafe_b64encode
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import httpx2
import pytest
from authlib.integrations.httpx_client import OAuth2Client  # type: ignore[import-untyped]
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_auth import EMAIL, finish, invite, start
from test_sessions import Clock, client, clock, db  # noqa: F401

from app import policy
from app.accounts import issue
from app.auth import login
from app.tables import Account


def test_disabled_while_waiting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = policy.serialize

    def disable_before_refresh(session: Session) -> None:
        lock(session)
        # Model the preceding writer without updating the cached actor.
        session.execute(
            update(Account)
            .values(active=False)
            .execution_options(synchronize_session=False)
        )

    monkeypatch.setattr(policy, "serialize", disable_before_refresh)
    response = client.post("/auth/invite", json={"email": EMAIL, "role": "Chief"})
    assert response.status_code == 401
    assert "url" not in response.json()


def test_invalid_session_id(client: TestClient) -> None:
    malformed = client.get("/sessions/not-a-uuid/candidate")
    missing = client.get(f"/sessions/{uuid4()}/candidate")
    assert malformed.status_code == missing.status_code == 404
    assert malformed.json() == missing.json()


def test_unavailable_target(client: TestClient, db: Session) -> None:
    disabled = Account(
        email=EMAIL, role="Interviewer", subject="disabled", active=False
    )
    db.add(disabled)
    db.commit()
    for uid in (disabled.id, uuid4()):
        response = client.post("/auth/fallback", json={"id": str(uid)})
        assert response.status_code == 404
        assert response.json() == {"detail": "Unknown account"}


def test_demotion_revokes_access(client: TestClient, db: Session, clock: Clock) -> None:
    second = Account(email=EMAIL, role="Chief", subject="second")
    db.add(second)
    db.flush()
    session = login(db, second, clock())
    recovery = issue(db, "recover", EMAIL, clock()).split("#login=")[1]
    assert client.post("/auth/demote", json={"id": str(second.id)}).status_code == 200
    client.cookies.clear()
    client.cookies.set("minos", session)
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/redeem", json={"token": recovery}).status_code == 400
    client.cookies.clear()
    assert finish(client, start(client), sub="second")
    assert client.get("/auth/me").json()["role"] == "Interviewer"
    assert client.post("/auth/staff").status_code == 403


@pytest.mark.parametrize(
    "outcome",
    [
        "success",
        "cancel",
        "invalid_grant",
        "token_timeout",
        "wrong_key",
        "wrong_nonce",
        "azp",
        "future_iat",
        "missing_email",
        "string_verified",
        "none",
        "HS256",
        "public_key_as_secret",
        "keys_down",
        "missing_token",
    ],
)
def test_google_callback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    token = invite(client)
    client.cookies.clear()
    response = client.post("/auth/google", json={"token": token})
    query = parse_qs(urlsplit(str(response.json()["url"])).query)
    key = RSAKey.generate_key(parameters={"kid": "local"})
    calls: list[str] = []

    def send(
        transport: object, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        calls.append(request.method)
        if request.method == "POST":
            assert str(request.url) == "https://oauth2.googleapis.com/token"
            form = parse_qs(request.content.decode())
            assert form["code"] == ["sample"]
            assert form["redirect_uri"] == query["redirect_uri"]
            verifier = form["code_verifier"][0]
            challenge = (
                urlsafe_b64encode(sha256(verifier.encode()).digest())
                .decode()
                .rstrip("=")
            )
            assert query["code_challenge"] == [challenge]
            if outcome == "invalid_grant":
                return httpx.Response(400, json={"error": "invalid_grant"})
            if outcome == "token_timeout":
                raise httpx2.ReadTimeout("Token endpoint unavailable")
            if outcome == "missing_token":
                return httpx.Response(200, json={"access_token": "local"})
            now = int(time.time())
            claims = {
                "iss": "https://accounts.google.com",
                "aud": "test-client",
                "sub": "local",
                "iat": now,
                "exp": now + 300,
                "email": EMAIL,
                "email_verified": True,
                "nonce": "wrong" if outcome == "wrong_nonce" else query["nonce"][0],
            }
            if outcome == "azp":
                claims["azp"] = "another-client"
            if outcome == "future_iat":
                claims["iat"] = now + 120
            if outcome == "missing_email":
                del claims["email"]
            if outcome == "string_verified":
                claims["email_verified"] = "true"
            encoded = jwt.encode({"alg": "RS256", "kid": "local"}, claims, key)
            if outcome in {"none", "HS256", "public_key_as_secret"}:
                # Unsupported algorithms must fail before any key is selected.
                algorithm = "none" if outcome == "none" else "HS256"
                header = json.dumps({"alg": algorithm, "kid": "local"}).encode()
                payload = encoded.split(".")[1]
                encoded = (
                    urlsafe_b64encode(header).decode().rstrip("=") + "." + payload + "."
                )
                if algorithm == "HS256":
                    encoded += "AAAA"
            return httpx.Response(
                200, json={"access_token": "local", "id_token": encoded}
            )
        assert str(request.url) == "https://www.googleapis.com/oauth2/v3/certs"
        if outcome == "keys_down":
            return httpx.Response(503, request=request)
        if outcome == "public_key_as_secret":
            # The key importer itself rejects public bytes as a shared secret.
            secret = urlsafe_b64encode(key.as_bytes(private=False)).decode().rstrip("=")
            candidate = {"kty": "oct", "kid": "local", "k": secret}
            return httpx.Response(200, request=request, json={"keys": [candidate]})
        public = (
            RSAKey.generate_key(parameters={"kid": "local"})
            if outcome == "wrong_key"
            else key
        )
        return httpx.Response(
            200, request=request, json={"keys": [public.as_dict(private=False)]}
        )

    # Authlib may use HTTPX2 while the public keys use HTTPX.
    monkeypatch.setattr(OAuth2Client, "send", send)
    monkeypatch.setattr(httpx.Client, "send", send)
    if outcome == "public_key_as_secret":
        from joserfc.jwk import KeySet, KeySetSerialization

        load = KeySet.import_key_set

        def check_key(data: KeySetSerialization) -> None:
            with pytest.raises(ValueError, match="Asymmetric public keys") as error:
                load(data)
            raise error.value

        monkeypatch.setattr(KeySet, "import_key_set", check_key)
    if outcome in {"none", "HS256"}:
        from joserfc.errors import UnsupportedAlgorithmError

        decode = jwt.decode

        def check_algorithm(*args: object, **kwargs: object) -> None:
            with pytest.raises(UnsupportedAlgorithmError) as error:
                decode(*args, **kwargs)  # type: ignore[arg-type]
            raise error.value

        monkeypatch.setattr(jwt, "decode", check_algorithm)
    path = "/auth/google/callback?state=" + query["state"][0]
    path += "&error=access_denied" if outcome == "cancel" else "&code=sample"
    result = client.get(path, follow_redirects=False)
    assert result.status_code == 303
    if outcome == "success":
        assert calls == ["POST", "GET"]
        assert result.headers["location"] == "http://localhost:3000/"
        assert client.get("/auth/me").json()["email"] == EMAIL
        return
    expected = [] if outcome == "cancel" else ["POST"]
    if outcome not in {"cancel", "invalid_grant", "token_timeout"}:
        expected.append("GET")
    assert calls == expected
    assert result.headers["location"] == "http://localhost:3000/?signin=failed"
    assert client.get("/auth/me").status_code == 401
    assert not finish(client, path)
    assert finish(client, start(client, token))
