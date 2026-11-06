from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth

app = FastAPI()


@app.get("/me")
def me(user: auth.CurrentUser) -> dict[str, str]:
    return {"id": user.id, "role": user.role}


@app.get("/username")
def username(user: auth.CurrentUser) -> dict[str, str]:
    return {"username": user.username}


client = TestClient(app)
ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_test"


@pytest.fixture
def token_factory(monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    monkeypatch.setenv("DEBUG_AUTH", "0")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "ap-south-1_test")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    monkeypatch.setenv("AWS_REGION_NAME", "ap-south-1")
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk.update(kid="local-key", use="sig", alg="RS256")
    jwks = jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json")
    monkeypatch.setattr(jwks, "fetch_data", lambda: {"keys": [public_jwk]})
    monkeypatch.setattr(auth, "jwks_client", lambda issuer: jwks)

    def token(**overrides: Any) -> str:
        claims = {
            "iss": ISSUER, "sub": "opaque-cognito-sub", "client_id": "test-client",
            "token_use": "access", "exp": datetime.now(UTC) + timedelta(minutes=5),
            "cognito:groups": ["teacher"],
        }
        claims.update(overrides)
        return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "local-key"})

    return token


def assert_unauthorized(headers: dict[str, str]) -> None:
    response = client.get("/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(("groups", "role"), [(["teacher"], "teacher"), (["student"], "student"), ([], "student")])
def test_valid_jwt(token_factory, groups, role):
    token = token_factory(**{"cognito:groups": groups})
    response = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {"id": "opaque-cognito-sub", "role": role}


@pytest.mark.parametrize("overrides", [
    {"exp": datetime.now(UTC) - timedelta(minutes=1)},
    {"client_id": "wrong-client"},
    {"token_use": "id"},
    {"iss": "https://wrong-issuer.example"},
    {"exp": None},
    {"sub": 123},
])
def test_invalid_jwt(token_factory, overrides):
    assert_unauthorized({"Authorization": f"Bearer {token_factory(**overrides)}"})


def test_missing_token(token_factory):
    assert_unauthorized({})


def test_invalid_signature(token_factory):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode({"sub": "intruder"}, other_key, algorithm="RS256", headers={"kid": "local-key"})
    assert_unauthorized({"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize("value", ["Bearer malformed", "Basic dGVzdA=="])
def test_malformed_authorization(token_factory, value):
    assert_unauthorized({"Authorization": value})


def test_debug_headers_ignored(token_factory):
    debug = {"X-Debug-User": "arbitrary-sub", "X-Debug-Role": "invalid-role"}
    assert_unauthorized(debug)
    token = token_factory(**{"cognito:groups": ["student"]})
    response = client.get("/me", headers={**debug, "Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {"id": "opaque-cognito-sub", "role": "student"}


def test_debug_disabled_by_default(token_factory, monkeypatch):
    monkeypatch.delenv("DEBUG_AUTH")
    assert_unauthorized({"X-Debug-Role": "teacher"})


def test_debug_accepts_string_sub(monkeypatch):
    monkeypatch.setenv("DEBUG_AUTH", "1")
    response = client.get("/me", headers={"X-Debug-User": "local-teacher", "X-Debug-Role": "teacher"})
    assert response.json() == {"id": "local-teacher", "role": "teacher"}


def test_username_from_access_token(token_factory):
    token = token_factory(username="cognito-username")
    response = client.get("/username", headers={"Authorization": f"Bearer {token}"})
    assert response.json() == {"username": "cognito-username"}


def test_debug_username_uses_debug_id(monkeypatch):
    monkeypatch.setenv("DEBUG_AUTH", "1")
    response = client.get("/username", headers={"X-Debug-User": "local-teacher"})
    assert response.json() == {"username": "local-teacher"}
