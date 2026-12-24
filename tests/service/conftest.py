"""Тесты с базой работают на временной базе PostgreSQL, схему создаёт Alembic."""

import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_current_user, get_predictor
from src.service.db.models import Base
from src.service.db.session import get_engine
from src.service.main import create_app
from src.service.repositories.users import UserRepository
from src.service.schemas.prediction import PredictionRequest, PredictionResult
from src.service.schemas.user import CurrentUser

ROOT = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def no_personal_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Тесты не должны видеть .env разработчика и писать в его базу."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("MODEL_DIR", str(ROOT / "artifacts"))  # рабочая папка теперь другая


@pytest.fixture(scope="session")
def empty_database() -> Iterator[str]:
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        if os.environ.get("CI"):
            pytest.fail("В CI нужен TEST_DATABASE_URL, иначе тесты базы не проверяются")
        pytest.skip("Нет TEST_DATABASE_URL, как запустить: docs/checkpoint_4.md")
    name = f"apollo_test_{uuid4().hex[:12]}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    url = make_url(server).set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        get_engine(url).dispose()
        get_engine.cache_clear()
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture(scope="session")
def alembic_config(empty_database: str) -> Iterator[Config]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", empty_database)
        config = Config(ROOT / "alembic.ini")
        command.upgrade(config, "head")
    yield config


@pytest.fixture
def database_url(empty_database: str, alembic_config: Config) -> str:
    """База с таблицами и без строк."""
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with get_engine(empty_database).begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY"))
    return empty_database


@pytest.fixture
def session(database_url: str) -> Iterator[Session]:
    with Session(get_engine(database_url)) as session:
        yield session


@pytest.fixture
def users(database_url: str) -> list[CurrentUser]:
    with Session(get_engine(database_url)) as session:
        repository = UserRepository(session)
        created = [repository.create(name, "not-a-real-hash") for name in ("anna", "boris")]
        return [CurrentUser(id=user.id, username=user.username) for user in created]


class FakePredictor:
    """Вероятность задаётся в zone_id: ES-0.8 даёт long, ES-0.2 даёт short."""

    def predict(self, request: PredictionRequest) -> PredictionResult:
        symbol, probability = request.zone_id.split("-")
        return PredictionResult(
            model_id=request.model_id,
            zone_id=request.zone_id,
            symbol=symbol,
            direction="long" if float(probability) > 0.5 else "short",
            probability_long=float(probability),
        )


class Service:
    """Приложение с настоящей базой. Подменены только вход и модель."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def client(self, user: CurrentUser | None) -> TestClient:
        """Каждый вызов создаёт новое приложение, как после перезапуска."""
        app = create_app()
        settings = Settings(database_url=SecretStr(self.database_url))
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_predictor] = FakePredictor
        if user is not None:
            app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)


@pytest.fixture
def service(database_url: str) -> Service:
    return Service(database_url)
