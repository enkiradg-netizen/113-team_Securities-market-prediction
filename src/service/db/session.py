from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from src.service.core.config import Settings, get_settings


@lru_cache
def get_engine(database_url: str) -> Engine:
    """Один пул соединений на всё приложение."""
    return create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5})


def get_session(settings: Annotated[Settings, Depends(get_settings)]) -> Iterator[Session]:
    """Отдельная сессия на каждый запрос. Закрывается и после ошибки."""
    if settings.database_url is None:
        raise HTTPException(status_code=503, detail="Не задан DATABASE_URL")
    with Session(get_engine(settings.database_url.get_secret_value())) as session:
        yield session
