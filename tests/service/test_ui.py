import json
from collections.abc import Iterator
from pathlib import Path
from secrets import token_hex
from typing import Any

import pandas as pd
import pytest
import requests
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from src.service.main import create_app

APP = Path(__file__).resolve().parents[2] / "src/ui/app.py"


@pytest.fixture
def ui(monkeypatch: pytest.MonkeyPatch, database_url: str) -> Iterator[AppTest]:
    """Запросы Streamlit проходят через настоящее приложение и тестовую PostgreSQL."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET", token_hex(32))
    monkeypatch.setenv("APOLLO_API_URL", "http://testserver")
    with TestClient(create_app()) as api:

        def request(method: str, url: str, **kwargs: Any) -> Any:
            kwargs.pop("timeout", None)
            kwargs.pop("allow_redirects", None)
            return api.request(method, url, **kwargs)

        monkeypatch.setattr(requests, "request", request)
        yield AppTest.from_file(str(APP), default_timeout=20).run()


def submit(ui: AppTest, password: str) -> None:
    ui.text_input[0].set_value("anna")
    ui.text_input[1].set_value(password)
    ui.form_submit_button[0].click().run()
    assert not ui.exception


def test_chart_windows_match_all_prediction_zones() -> None:
    artifacts = APP.parents[2] / "artifacts"
    zones = pd.read_parquet(artifacts / "zones.parquet").set_index("zone_id")
    candles = pd.read_parquet(artifacts / "charts.parquet")
    assert not candles.duplicated(["zone_id", "time"]).any()
    assert (candles["low"] <= candles[["open", "close"]].min(axis=1)).all()
    assert (candles["high"] >= candles[["open", "close"]].max(axis=1)).all()
    groups = candles.groupby("zone_id")
    assert set(groups.groups) == set(zones.index)
    last = groups.last().loc[zones.index]
    assert (last["time"] == zones["formed_time"]).all()
    assert (groups["time"].max().loc[zones.index] == zones["formed_time"]).all()
    assert (last["box_hi"] > last["box_lo"]).all()
    assert (groups["time"].min().loc[zones.index] < last["p1_time"]).all()
    expected = last["box_lo"] + zones["close_pos"] * (last["box_hi"] - last["box_lo"])
    pd.testing.assert_series_equal(last["close"], expected, check_names=False)


def test_ui_chart_changes_before_prediction(ui: AppTest) -> None:
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "example passphrase")
    for symbol in ["CL", "ES"]:
        ui.selectbox[1].select(symbol).run()
        for zone in ui.selectbox[2].options[:2]:
            ui.selectbox[2].select(zone).run()
            assert not ui.exception and not ui.dataframe
            (chart,) = ui.get("vega_lite_chart")
            assert zone in chart.proto.alt
            bars = pd.read_parquet(
                APP.parents[2] / "artifacts/charts.parquet", filters=[("zone_id", "=", zone)]
            )
            hours = json.loads(chart.proto.spec)["encoding"]["x"]["scale"]["domain"]
            assert hours == bars["time"].sort_values().dt.strftime("%d.%m %H:%M").tolist()
    ui.button(key="predict").click().run()
    assert len(ui.get("vega_lite_chart")) == 1
    assert ui.dataframe[0].value["Зона"].tolist() == [ui.selectbox[2].value]


def test_missing_candles_do_not_block_forecast(
    ui: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(zone_id: str) -> pd.DataFrame:
        raise FileNotFoundError(zone_id)

    monkeypatch.setattr("src.ui.chart.candles", missing)
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "example passphrase")
    assert any("нет часовых свечей" in caption.value for caption in ui.caption)
    ui.button(key="predict").click().run()
    assert not ui.exception and len(ui.dataframe[0].value) == 1


def test_ui_register_predict_history_and_login(ui: AppTest) -> None:
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "example passphrase")
    ui.button(key="predict").click().run()
    assert not ui.exception
    ui.segmented_control[0].set_value("История").run()
    assert len(ui.dataframe[0].value) == 1
    ui.button(key="logout").click().run()
    assert "token" not in ui.session_state
    submit(ui, "incorrect password")
    assert ui.error
    submit(ui, "example passphrase")
    ui.segmented_control[0].set_value("История").run()
    assert len(ui.dataframe[0].value) == 1
    ui.button(key="clear").click().run()
    assert len(ui.dataframe[0].value) == 1
    ui.button(key="confirm_clear").click().run()
    assert not ui.exception and not ui.dataframe


def test_ui_session_expiry(ui: AppTest) -> None:
    ui.session_state["token"] = "expired"
    ui.run()
    assert not ui.exception and ui.warning
    assert "token" not in ui.session_state
    assert ui.form_submit_button[0].label == "Войти"


def test_ui_filters_models_and_stats(ui: AppTest) -> None:
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "example passphrase")
    ui.selectbox[0].select("boosting-v1").run()
    ui.selectbox[1].select("ES").run()
    ui.button(key="predict").click().run()
    assert ui.dataframe[0].value["Фьючерс"].tolist() == ["ES"]
    ui.segmented_control[0].set_value("История").run()
    ui.selectbox[0].select("logreg-v1").run()
    assert not ui.exception and not ui.dataframe
    ui.selectbox[0].select("boosting-v1").run()
    assert len(ui.dataframe[0].value) == 1
    ui.segmented_control[0].set_value("Модели").run()
    assert len(ui.metric) == 6
    ui.segmented_control[0].set_value("Статистика").run()
    assert ui.success and ui.metric[0].value == "1"


def test_ui_registration_validation_and_duplicate(ui: AppTest) -> None:
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "short")
    assert ui.error and "token" not in ui.session_state
    submit(ui, "example passphrase")
    ui.button(key="logout").click().run()
    ui.segmented_control[0].set_value("Регистрация").run()
    submit(ui, "different password")
    assert "занято" in ui.error[0].value
    assert "token" not in ui.session_state
