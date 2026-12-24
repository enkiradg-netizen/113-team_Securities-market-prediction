from functools import cache
from typing import Protocol

from src.service.core.security import passwords
from src.service.schemas.auth import Registration
from src.service.schemas.user import CurrentUser


class UserRecord(Protocol):
    id: int
    username: str
    password_hash: str


class UserStore(Protocol):
    def get(self, user_id: int) -> UserRecord | None: ...
    def get_by_username(self, username: str) -> UserRecord | None: ...
    def create(self, username: str, password_hash: str) -> UserRecord:
        """При занятом имени вызвать UserExistsError из core.errors."""
        ...


def register_user(users: UserStore, data: Registration) -> CurrentUser:
    hashed = passwords.hash(data.password.get_secret_value())
    user = users.create(data.username, hashed)
    return CurrentUser(id=user.id, username=user.username)


@cache
def _dummy_hash() -> str:
    return passwords.hash("unused")


def authenticate(users: UserStore, username: str, password: str) -> CurrentUser | None:
    user = users.get_by_username(username.strip())
    # Даже для отсутствующего пользователя выполняем проверку Argon2.
    valid = passwords.verify(password, user.password_hash if user else _dummy_hash())
    if user is None or not valid:
        return None
    return CurrentUser(id=user.id, username=user.username)
