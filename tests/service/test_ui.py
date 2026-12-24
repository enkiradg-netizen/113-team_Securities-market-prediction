from collections.abc import Iterator
from pathlib import Path
from secrets import token_hex
from typing import Any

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
