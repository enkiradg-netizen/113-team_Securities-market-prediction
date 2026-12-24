from pathlib import Path
from secrets import token_hex

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.service.core.config import Settings, get_settings
from src.service.main import create_app

MODEL_DIR = Path(__file__).resolve().parents[2] / "artifacts"


@pytest.fixture(autouse=True)
def signing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", token_hex(32))


def make_app(
    database_url: str | None = None,
    model_dir: Path = MODEL_DIR,
) -> FastAPI:
    app = create_app()
    settings = Settings(
        database_url=SecretStr(database_url) if database_url else None,
        model_dir=model_dir,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return app


def test_info() -> None:
    app = make_app()

    with TestClient(app) as client:
        response = client.get("/info")

    assert response.status_code == 200

    data = response.json()

    assert data["name"] == app.title
    assert data["version"] == app.version
    assert data["description"] == app.description

    model_ids = {model["model_id"] for model in data["models"]["models"]}

    assert model_ids == {"logreg-v1", "boosting-v1"}


def test_info_missing_models(tmp_path: Path) -> None:
    app = make_app(model_dir=tmp_path)

    with TestClient(app) as client:
        response = client.get("/info")

    assert response.status_code == 503
    assert response.json()["detail"] == "Модели не загрузились"


def test_health(database_url: str) -> None:
    app = make_app(database_url=database_url)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_openapi_requires_ok_status() -> None:
    schema = create_app().openapi()
    success = schema["paths"]["/health"]["get"]["responses"]["200"]
    ref = success["content"]["application/json"]["schema"]["$ref"]
    model = schema["components"]["schemas"][ref.split("/")[-1]]
    assert "status" in model["required"]
    assert model["properties"]["status"]["const"] == "ok"


@pytest.mark.parametrize("secret", [None, "too-short", " " * 32])
def test_health_rejects_invalid_signing_key(
    database_url: str, monkeypatch: pytest.MonkeyPatch, secret: str | None
) -> None:
    if secret is None:
        monkeypatch.delenv("JWT_SECRET")
    else:
        monkeypatch.setenv("JWT_SECRET", secret)
    with TestClient(make_app(database_url=database_url)) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["detail"] == "Не настроен ключ JWT"


def test_health_missing_database_url() -> None:
    app = make_app()

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "Не задан DATABASE_URL"


def test_health_unavailable_database() -> None:
    app = make_app(database_url="postgresql+psycopg://apollo:apollo@127.0.0.1:1/postgres")

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "База данных недоступна"


def test_health_missing_models(database_url: str, tmp_path: Path) -> None:
    app = make_app(database_url=database_url, model_dir=tmp_path)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "Модели не загрузились"
