"""Основное приложение с PostgreSQL, настоящими JWT и моделями из artifacts."""

from collections.abc import Iterator
from secrets import token_hex

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.service.demo import create_demo_app
from src.service.main import create_app
from src.service.repositories.users import UserRepository

ANNA = {"username": "anna", "password": "first test passphrase"}
BORIS = {"username": "boris", "password": "second test passphrase"}


@pytest.fixture
def client(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET", token_hex(32))
    with TestClient(create_app()) as api:
        yield api


def login(client: TestClient, credentials: dict[str, str]) -> dict[str, str]:
    response = client.post("/auth/token", data=credentials)
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_registration_persists_across_app_instances(client: TestClient, session: Session) -> None:
    response = client.post("/auth/register", json=ANNA)
    assert response.status_code == 201
    user = UserRepository(session).get_by_username("anna")
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert ANNA["password"] not in user.password_hash
    assert response.json() == {"id": user.id, "username": "anna"}

    with TestClient(create_app()) as other:
        headers = login(other, ANNA)
        assert other.get("/auth/me", headers=headers).json() == response.json()

    session.delete(user)
    session.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_duplicate_registration_keeps_original_password(client: TestClient) -> None:
    assert client.post("/auth/register", json=ANNA).status_code == 201
    changed = {**ANNA, "password": "different passphrase"}
    assert client.post("/auth/register", json=changed).status_code == 409
    assert client.post("/auth/token", data=changed).status_code == 401
    assert client.post("/auth/token", data=ANNA).status_code == 200


def test_demo_cannot_read_or_change_database_stats(client: TestClient) -> None:
    assert client.post("/auth/register", json=ANNA).status_code == 201
    with TestClient(create_demo_app()) as demo:
        assert demo.post("/auth/token", data=ANNA).status_code == 401
        assert demo.post("/auth/register", json=BORIS).status_code == 201
        headers = login(demo, BORIS)
        assert demo.get("/stats", headers=headers).status_code == 503
        assert demo.get("/history", headers=headers).status_code == 503
        request = {"model_id": "logreg-v1", "zone_id": "CL-202608302200"}
        assert demo.post("/forward", headers=headers, json=request).status_code == 503
    assert client.post("/auth/token", data=BORIS).status_code == 401
    assert client.get("/stats", headers=login(client, ANNA)).json()["calls"] == 0


def test_jwt_isolates_predictions_and_history_deletion(client: TestClient) -> None:
    for credentials in (ANNA, BORIS):
        assert client.post("/auth/register", json=credentials).status_code == 201
    anna, boris = login(client, ANNA), login(client, BORIS)
    predictions = ((anna, "logreg-v1"), (boris, "boosting-v1"))
    for headers, model in predictions:
        request = {"model_id": model, "zone_id": "CL-202608302200"}
        assert client.post("/forward", headers=headers, json=request).status_code == 200

    for headers, model in predictions:
        page = client.get("/history", headers=headers).json()
        assert page["total"] == 1
        assert page["items"][0]["model_id"] == model

    assert client.delete("/history", headers=anna).json() == {"deleted": 1}
    assert client.get("/history", headers=anna).json()["total"] == 0
    assert client.get("/history", headers=boris).json()["total"] == 1
    stats = client.get("/stats", headers=boris).json()
    assert (stats["calls"], stats["errors"]) == (2, 0)
