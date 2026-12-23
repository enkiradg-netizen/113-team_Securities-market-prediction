from pathlib import Path
from secrets import token_hex

import pytest
from fastapi.testclient import TestClient

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import (
    get_current_user,
    get_history_writer,
    get_predictor,
    get_users,
)
from src.service.demo import MemoryUsers
from src.service.main import create_app
from src.service.schemas.prediction import PredictionRequest, PredictionResult
from src.service.schemas.user import CurrentUser

REQUEST = {"model_id": "logreg-v1", "zone_id": "ZC-202609291200"}


def test_forward_requires_authentication() -> None:
    with TestClient(create_app()) as client:
        response = client.post("/forward", json=REQUEST)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


class ExamplePredictor:
    def predict(self, request: PredictionRequest) -> PredictionResult:
        return PredictionResult(
            model_id=request.model_id,
            zone_id=request.zone_id,
            symbol="ZC",
            direction="short",
            probability_long=0.25,
        )


class MemoryHistory:
    def __init__(self) -> None:
        self.records: list[tuple[int, PredictionResult]] = []

    def save(self, user_id: int, result: PredictionResult) -> None:
        self.records.append((user_id, result))


def test_forward_rejects_an_invalid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", token_hex(32))
    app = create_app()
    history = MemoryHistory()
    app.dependency_overrides[get_predictor] = lambda: ExamplePredictor()
    app.dependency_overrides[get_history_writer] = lambda: history
    with TestClient(app) as client:
        response = client.post("/forward", json=REQUEST, headers={"Authorization": "Bearer fake"})
    assert response.status_code == 401
    assert "fake" not in response.text
    assert not history.records


def test_forward_uses_the_user_from_the_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("JWT_SECRET", token_hex(32))
    monkeypatch.setenv("MODEL_DIR", str(Path(__file__).resolve().parents[2] / "artifacts"))
    users = MemoryUsers()
    history = MemoryHistory()

    def new_client() -> TestClient:
        app = create_app()
        app.dependency_overrides[get_users] = lambda: users
        app.dependency_overrides[get_history_writer] = lambda: history
        return TestClient(app)

    accounts = [{"username": name, "password": "example for tests"} for name in ("anna", "boris")]
    with new_client() as client:
        registered = []
        for data in accounts:
            registration = client.post("/auth/register", json=data)
            assert registration.status_code == 201
            registered.append(registration.json())

    # Второй экземпляр приложения использует те же хранилища и настоящую модель.
    with new_client() as client:
        for credentials, user in zip(accounts, registered, strict=True):
            login = client.post("/auth/token", data=credentials)
            assert login.status_code == 200
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            assert client.get("/auth/me", headers=headers).json() == user
            response = client.post("/forward", headers=headers, json=REQUEST)
            assert response.status_code == 200
            assert history.records[-1] == (
                user["id"],
                PredictionResult.model_validate(response.json()),
            )
    assert len(history.records) == 2
    assert history.records[0][0] != history.records[1][0]


def test_forward_saves_only_valid_predictions_for_authenticated_user() -> None:
    app = create_app()
    history = MemoryHistory()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=7, username="tester")
    app.dependency_overrides[get_predictor] = lambda: ExamplePredictor()
    app.dependency_overrides[get_history_writer] = lambda: history

    with TestClient(app) as client:
        invalid = client.post("/forward", json={**REQUEST, "user_id": 8})
        assert invalid.status_code == 422
        assert not history.records

        response = client.post("/forward", json=REQUEST)
        assert response.status_code == 200
        assert response.json() == {
            **REQUEST,
            "symbol": "ZC",
            "direction": "short",
            "probability_long": 0.25,
        }
        assert history.records == [(7, PredictionResult.model_validate(response.json()))]

    with TestClient(create_app()) as independent:
        assert independent.post("/forward", json=REQUEST).status_code == 401


def test_unavailable_components_do_not_return_a_prediction(tmp_path: Path) -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(model_dir=tmp_path)
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=7, username="tester")
    with TestClient(app) as client:
        assert client.post("/forward", json=REQUEST).status_code == 503
        app.dependency_overrides[get_predictor] = lambda: ExamplePredictor()
        assert client.post("/forward", json=REQUEST).status_code == 503
