"""Точки подключения компонентов. До интеграции доступ к прогнозам закрыт."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from src.service.core.contracts import HistoryWriter, Predictor
from src.service.db.session import get_session
from src.service.repositories.history import HistoryRepository
from src.service.repositories.stats import StatsRepository
from src.service.schemas.user import CurrentUser

bearer = HTTPBearer(bearerFormat="JWT")


def get_current_user(
    token: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> CurrentUser:
    raise HTTPException(status_code=503, detail="Проверка JWT ещё не подключена")


def get_predictor() -> Predictor:
    raise HTTPException(status_code=503, detail="Модель ещё не подключена")


def get_history(session: Annotated[Session, Depends(get_session)]) -> HistoryRepository:
    return HistoryRepository(session)


def get_history_writer(session: Annotated[Session, Depends(get_session)]) -> HistoryWriter:
    return HistoryRepository(session)


def get_stats(session: Annotated[Session, Depends(get_session)]) -> StatsRepository:
    return StatsRepository(session)
