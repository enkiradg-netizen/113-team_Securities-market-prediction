import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from src.service.core.errors import UserExistsError
from src.service.repositories.users import UserRepository


def test_migrations_match_models_and_can_be_rolled_back(
    alembic_config: Config, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.check(alembic_config)  # ошибка, если таблицы поменяли, а миграцию не создали

    engine = create_engine(database_url)
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(alembic_config, "head")
    assert {"users", "predictions", "forward_calls"} <= set(inspect(engine).get_table_names())
    engine.dispose()


def test_users_are_found_by_name_and_id(session: Session) -> None:
    users = UserRepository(session)
    created = users.create("anna", "hash")
    assert users.get(created.id) is created
    assert users.get_by_username("anna") is created
    assert users.get_by_username("ANNA") is None
    assert users.get(created.id + 1) is None


def test_username_is_unique(session: Session) -> None:
    users = UserRepository(session)
    users.create("anna", "hash")
    with pytest.raises(UserExistsError):
        users.create("anna", "other")
    found = users.get_by_username("anna")
    assert found is not None and found.password_hash == "hash"
