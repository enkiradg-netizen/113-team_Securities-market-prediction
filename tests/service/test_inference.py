"""Прогноз на настоящих моделях из папки artifacts."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.models.exit_side import TRAIN_START
from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_current_user, get_history_writer
from src.service.main import create_app
from src.service.ml.predictor import load_predictor
from src.service.schemas.prediction import PredictionResult
from src.service.schemas.user import CurrentUser

HERE = Path(__file__).parent
ARTIFACTS = HERE.parents[1] / "artifacts"
EXAMPLE = json.loads((HERE / "forward_example.json").read_text(encoding="utf-8"))


class MemoryHistory:
    def __init__(self) -> None:
        self.records: list[tuple[int, PredictionResult]] = []

    def save(self, user_id: int, result: PredictionResult) -> None:
        self.records.append((user_id, result))


@pytest.fixture
def history() -> MemoryHistory:
    return MemoryHistory()


def make_client(history: MemoryHistory, model_dir: Path) -> TestClient:
    """Сервис с моделями из папки model_dir. Подменяю только вход и базу."""
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(model_dir=model_dir)
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=7, username="tester")
    app.dependency_overrides[get_history_writer] = lambda: history
    return TestClient(app)


@pytest.fixture
def client(history: MemoryHistory) -> TestClient:
    return make_client(history, ARTIFACTS)


def test_example_gives_expected_answer(client: TestClient, history: MemoryHistory) -> None:
    response = client.post("/forward", json=EXAMPLE["request"])
    assert response.status_code == 200
    # В примере вероятность округлена до 4 знаков.
    probability = pytest.approx(EXAMPLE["response"]["probability_long"], abs=1e-4)
    assert response.json() == {**EXAMPLE["response"], "probability_long": probability}
    assert history.records == [(7, PredictionResult.model_validate(response.json()))]


@pytest.mark.parametrize("model_id", ["logreg-v1", "boosting-v1"])
def test_api_answer_equals_model_prediction(client: TestClient, model_id: str) -> None:
    model = joblib.load(ARTIFACTS / f"{model_id}.joblib")
    zones = pd.read_parquet(ARTIFACTS / "zones.parquet").set_index("zone_id")
    expected = pd.Series(model.predict_proba(zones[model.feature_names_in_])[:, 1], zones.index)
    # Каждая трёхсотая консолидация и та, где модель сомневается сильнее всего.
    most_doubtful = (expected - 0.5).abs().idxmin()
    for zone_id in [*zones.index[::300], most_doubtful]:
        answer = client.post("/forward", json={"model_id": model_id, "zone_id": zone_id}).json()
        assert answer["probability_long"] == pytest.approx(expected[zone_id])
        assert answer["direction"] == ("long" if expected[zone_id] > 0.5 else "short")
        assert answer["symbol"] == zones.loc[zone_id, "symbol"]


@pytest.mark.parametrize("field", ["model_id", "zone_id"])
def test_unknown_model_or_zone_is_404(
    client: TestClient, history: MemoryHistory, field: str
) -> None:
    response = client.post("/forward", json={**EXAMPLE["request"], field: "unknown"})
    assert response.status_code == 404
    assert "unknown" in response.json()["detail"]
    assert not history.records


@pytest.mark.parametrize("problem", ["missing", "broken"])
def test_bad_model_files_are_503(history: MemoryHistory, tmp_path: Path, problem: str) -> None:
    shutil.copytree(ARTIFACTS, tmp_path, dirs_exist_ok=True)
    model_file = tmp_path / "logreg-v1.joblib"
    if problem == "missing":
        model_file.unlink()
    else:
        model_file.write_bytes(model_file.read_bytes()[:500])
    client = make_client(history, tmp_path)
    assert client.post("/forward", json=EXAMPLE["request"]).status_code == 503
    assert not history.records


@pytest.mark.parametrize(
    "spoil",
    [
        pytest.param(lambda zones: zones.drop(columns="close_pos"), id="no_feature"),
        pytest.param(lambda zones: zones.drop(columns="symbol"), id="no_symbol"),
        pytest.param(lambda zones: zones.assign(symbol=""), id="empty_symbol"),
        pytest.param(lambda zones: zones.assign(close_pos=float("nan")), id="empty_feature"),
        pytest.param(lambda zones: pd.concat([zones, zones.tail(1)]), id="repeated_zone"),
    ],
)
def test_zones_that_do_not_fit_models_are_503(
    history: MemoryHistory, tmp_path: Path, spoil: Callable[[pd.DataFrame], pd.DataFrame]
) -> None:
    """Таблица читается, но прогноз по ней посчитать нельзя."""
    shutil.copytree(ARTIFACTS, tmp_path, dirs_exist_ok=True)
    spoil(pd.read_parquet(ARTIFACTS / "zones.parquet")).to_parquet(tmp_path / "zones.parquet")
    client = make_client(history, tmp_path)
    assert client.post("/forward", json=EXAMPLE["request"]).status_code == 503
    assert not history.records


def test_zones_are_new_for_models_and_have_no_answer() -> None:
    predictor = load_predictor(ARTIFACTS)
    assert predictor.info.train.first_day >= TRAIN_START.date()
    assert predictor.zones["formed_time"].min().date() >= predictor.info.train.last_day
    assert len(predictor.zones) == predictor.info.test.zones
    known_later = {"target", "label", "exit_time", "duration"}
    known_later |= {"ceil_lp", "ceil_slp", "bottom_lp", "bottom_slp"}
    assert not known_later & set(predictor.zones.columns)
