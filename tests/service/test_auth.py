from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_hex
from typing import Annotated

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from src.service.core.config import Settings, get_settings
from src.service.demo import MemoryUsers, create_demo_app
from src.service.main import create_app
from src.service.schemas.auth import Registration
from src.service.services.auth import register_user

CREDENTIALS = {"username": "alex", "password": "test passphrase 123"}


def test_swagger_uses_token_endpoint_for_protected_routes() -> None:
    schema = create_app().openapi()
    scheme = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert scheme["flows"]["password"]["tokenUrl"] == "auth/token"
    for path, method in [
        ("/auth/me", "get"),
        ("/forward", "post"),
        ("/history", "get"),
        ("/history", "delete"),
        ("/stats", "get"),
    ]:
        assert schema["paths"][path][method]["security"] == [{"OAuth2PasswordBearer": []}]


def test_default_app_requires_database_for_registration_and_login(secret: str) -> None:
    with TestClient(create_app()) as client:
        assert client.post("/auth/register", json=CREDENTIALS).status_code == 503
        assert client.post("/auth/token", data=CREDENTIALS).status_code == 503


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    monkeypatch.chdir(tmp_path)
    key = token_hex(32)
    monkeypatch.setenv("JWT_SECRET", key)
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "15")
    return key


@pytest.fixture
def client(secret: str) -> Iterator[TestClient]:
    with TestClient(create_demo_app()) as test_client:
        yield test_client


def test_registration_stores_only_argon2_hash() -> None:
    users = MemoryUsers()
    registered = register_user(users, Registration.model_validate(CREDENTIALS))
    user = users.get(registered.id)
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert CREDENTIALS["password"] not in user.password_hash


def test_registration_login_and_me(client: TestClient, secret: str) -> None:
    anonymous = client.get("/auth/me")
    assert anonymous.status_code == 401
    assert anonymous.headers["WWW-Authenticate"] == "Bearer"
    registered = client.post("/auth/register", json=CREDENTIALS)
    assert registered.status_code == 201
    user = registered.json()
    assert user == {"id": user["id"], "username": "alex"}
    assert client.post("/auth/register", json=CREDENTIALS).status_code == 409
    response = client.post("/auth/token", data=CREDENTIALS)
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["access_token"]
    claims = jwt.decode(token, secret, algorithms=["HS256"])
    assert claims["sub"] == str(user["id"])
    assert claims["exp"] - claims["iat"] == 15 * 60
    assert "password" not in claims
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/auth/me", headers=headers).json() == user


def test_wrong_login_and_unknown_user_are_indistinguishable(client: TestClient) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    wrong = client.post("/auth/token", data={**CREDENTIALS, "password": "incorrect"})
    unknown = client.post("/auth/token", data={**CREDENTIALS, "username": "bob"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "incorrect" not in wrong.text


@pytest.mark.parametrize("username", ["  ", "x" * 65, "bad\x00name"])
def test_invalid_username(client: TestClient, username: str) -> None:
    response = client.post("/auth/register", json={**CREDENTIALS, "username": username})
    assert response.status_code == 422
    assert CREDENTIALS["password"] not in response.text


@pytest.mark.parametrize("password", [" " * 8, "\t \n\u00a0" * 2])
def test_registration_rejects_whitespace_only_password(client: TestClient, password: str) -> None:
    response = client.post("/auth/register", json={**CREDENTIALS, "password": password})
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "password"]
    assert "input" not in error


def test_password_preserves_leading_and_trailing_spaces(client: TestClient) -> None:
    credentials = {**CREDENTIALS, "password": " test passphrase 123 "}
    assert client.post("/auth/register", json=credentials).status_code == 201
    assert client.post("/auth/token", data=credentials).status_code == 200
    assert client.post("/auth/token", data=CREDENTIALS).status_code == 401


def test_validation_error_does_not_echo_password(client: TestClient) -> None:
    response = client.post("/auth/register", json={"username": "alex", "password": "short"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert '"short"' not in response.text
    response = client.post("/auth/register", json={"password": CREDENTIALS["password"]})
    assert response.status_code == 422
    assert CREDENTIALS["password"] not in response.text


def test_rejects_invalid_tokens(client: TestClient, secret: str) -> None:
    user = client.post("/auth/register", json=CREDENTIALS).json()
    sub = str(user["id"])
    now = datetime.now(UTC)
    valid = {"sub": sub, "exp": now + timedelta(minutes=5)}
    for token in [
        "fake",
        jwt.encode(valid, token_hex(32), algorithm="HS256"),
        jwt.encode(valid, secret, algorithm="HS512"),
        jwt.encode({"sub": sub, "exp": now - timedelta(seconds=1)}, secret),
        jwt.encode({"sub": sub}, secret),
        jwt.encode({"exp": valid["exp"]}, secret),
        jwt.encode({**valid, "sub": "not-an-id"}, secret),
        jwt.encode({**valid, "sub": str(user["id"] + 1)}, secret),
    ]:
        response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert token not in response.text


@pytest.mark.parametrize("key", ["", "too-short"])
def test_unconfigured_secret_fails_closed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("JWT_SECRET", key)
    client.post("/auth/register", json=CREDENTIALS)
    assert client.post("/auth/token", data=CREDENTIALS).status_code == 503
    response = client.get("/auth/me", headers={"Authorization": "Bearer fake"})
    assert response.status_code == 503


@pytest.mark.parametrize("source", ["environment", ".env"])
def test_demo_ignores_database_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source: str
) -> None:
    monkeypatch.chdir(tmp_path)
    url = "postgresql+psycopg://localhost/example"
    if source == ".env":
        monkeypatch.delenv("DATABASE_URL", raising=False)
        (tmp_path / ".env").write_text(f"DATABASE_URL={url}\n", encoding="utf-8")
    else:
        monkeypatch.setenv("DATABASE_URL", url)
    app = create_demo_app()

    @app.get("/test/database-configured")
    def database_configured(settings: Annotated[Settings, Depends(get_settings)]) -> bool:
        return settings.database_url is not None

    with TestClient(app) as client:
        assert client.get("/test/database-configured").json() is False
    assert get_settings().database_url is not None


def test_demo_accounts_do_not_survive_restart(client: TestClient) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    token = client.post("/auth/token", data=CREDENTIALS).json()["access_token"]
    with TestClient(create_demo_app()) as other:
        assert other.post("/auth/token", data=CREDENTIALS).status_code == 401
        assert other.post("/auth/register", json=CREDENTIALS).status_code == 201
        assert (
            other.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        )
