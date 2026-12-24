"""Локальный запуск без БД. У каждого экземпляра приложения свои пользователи."""

from dataclasses import dataclass, field
from secrets import randbits
from threading import Lock

from fastapi import FastAPI

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_users
from src.service.core.errors import UserExistsError
from src.service.main import create_app


@dataclass
class DemoUser:
    id: int
    username: str
    password_hash: str = field(repr=False)


class MemoryUsers:
    def __init__(self) -> None:
        self._users: dict[int, DemoUser] = {}
        self._names: dict[str, DemoUser] = {}
        self._lock = Lock()

    def get(self, user_id: int) -> DemoUser | None:
        return self._users.get(user_id)

    def get_by_username(self, username: str) -> DemoUser | None:
        return self._names.get(username)

    def create(self, username: str, password_hash: str) -> DemoUser:
        with self._lock:
            if username in self._names:
                raise UserExistsError(username)
            # После перезапуска старый токен не должен указывать на первого нового пользователя.
            user_id = randbits(53)
            while not user_id or user_id in self._users:
                user_id = randbits(53)
            user = DemoUser(user_id, username, password_hash)
            self._users[user_id] = self._names[username] = user
            return user


def _demo_settings() -> Settings:
    # История и статистика демоверсии не должны обращаться к БД из окружения или .env.
    return Settings(database_url=None)


def create_demo_app() -> FastAPI:
    app = create_app()
    users = MemoryUsers()
    app.dependency_overrides[get_settings] = _demo_settings
    app.dependency_overrides[get_users] = lambda: users
    return app
