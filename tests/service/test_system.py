from pathlib import Path

from fastapi.testclient import TestClient

from src.service.core.config import Settings, get_settings
from src.service.main import create_app


def test_info() -> None:
    app = create_app()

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
    app = create_app()

    def override_settings() -> Settings:
        return Settings(model_dir=tmp_path)

    app.dependency_overrides[get_settings] = override_settings

    with TestClient(app) as client:
        response = client.get("/info")

    assert response.status_code == 503
    assert response.json()["detail"] == "Модели не загрузились"
