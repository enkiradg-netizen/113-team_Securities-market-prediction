from pathlib import Path

from fastapi.testclient import TestClient

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_current_user, get_history_writer, get_predictor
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


def test_placeholder_never_accepts_an_arbitrary_token() -> None:
    app = create_app()
    history = MemoryHistory()
    app.dependency_overrides[get_predictor] = lambda: ExamplePredictor()
    app.dependency_overrides[get_history_writer] = lambda: history
    with TestClient(app) as client:
        response = client.post("/forward", json=REQUEST, headers={"Authorization": "Bearer fake"})
    assert response.status_code == 503
    assert "fake" not in response.text
    assert not history.records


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
