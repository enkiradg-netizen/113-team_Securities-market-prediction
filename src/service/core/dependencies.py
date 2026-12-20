"""Точки подключения компонентов. До интеграции доступ к прогнозам закрыт."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.service.core.contracts import HistoryWriter, Predictor
from src.service.schemas.user import CurrentUser

bearer = HTTPBearer(bearerFormat="JWT")


def get_current_user(
    token: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> CurrentUser:
    raise HTTPException(status_code=503, detail="Проверка JWT ещё не подключена")


def get_predictor() -> Predictor:
    raise HTTPException(status_code=503, detail="Модель ещё не подключена")


def get_history_writer() -> HistoryWriter:
    raise HTTPException(status_code=503, detail="Хранилище прогнозов ещё не подключено")
