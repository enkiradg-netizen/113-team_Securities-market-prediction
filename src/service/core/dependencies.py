"""Точки подключения компонентов. До интеграции доступ к прогнозам закрыт."""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.service.core.config import Settings, get_settings
from src.service.core.contracts import HistoryWriter
from src.service.ml.predictor import ZonePredictor, load_predictor
from src.service.schemas.user import CurrentUser

logger = logging.getLogger(__name__)
bearer = HTTPBearer(bearerFormat="JWT")


def get_current_user(
    token: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> CurrentUser:
    raise HTTPException(status_code=503, detail="Проверка JWT ещё не подключена")


def get_predictor(settings: Annotated[Settings, Depends(get_settings)]) -> ZonePredictor:
    try:
        return load_predictor(settings.model_dir)
    except Exception as error:  # файлов нет, они не читаются или не подходят друг к другу
        logger.exception("Не удалось загрузить модели из папки %s", settings.model_dir)
        raise HTTPException(status_code=503, detail="Модели не загрузились") from error


def get_history_writer() -> HistoryWriter:
    raise HTTPException(status_code=503, detail="Хранилище прогнозов ещё не подключено")
