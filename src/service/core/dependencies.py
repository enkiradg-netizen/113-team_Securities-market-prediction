"""Зависимости маршрутов FastAPI."""

import logging
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from src.service.core.config import Settings, get_settings
from src.service.core.contracts import HistoryWriter
from src.service.core.security import read_user_id
from src.service.db.session import get_session
from src.service.ml.predictor import ZonePredictor, load_predictor
from src.service.repositories.history import HistoryRepository
from src.service.repositories.stats import StatsRepository
from src.service.repositories.users import UserRepository
from src.service.schemas.user import CurrentUser
from src.service.services.auth import UserStore

logger = logging.getLogger(__name__)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")


def get_users(session: Annotated[Session, Depends(get_session)]) -> UserStore:
    return UserRepository(session)


def get_signing_key(settings: Annotated[Settings, Depends(get_settings)]) -> str:
    key = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
    if len(key.strip().encode()) < 32:
        raise HTTPException(status_code=503, detail="Не настроен ключ JWT")
    return key


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Не удалось подтвердить учётные данные",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_token_subject(
    token: Annotated[str, Depends(oauth2_scheme)],
    key: Annotated[str, Depends(get_signing_key)],
) -> int:
    try:
        return read_user_id(token, key)
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError) as error:
        raise unauthorized() from error


def get_current_user(
    user_id: Annotated[int, Depends(get_token_subject)],
    users: Annotated[UserStore, Depends(get_users)],
) -> CurrentUser:
    user = users.get(user_id)
    if user is None:
        raise unauthorized()
    return CurrentUser(id=user.id, username=user.username)


def get_predictor(settings: Annotated[Settings, Depends(get_settings)]) -> ZonePredictor:
    try:
        return load_predictor(settings.model_dir)
    except Exception as error:  # файлов нет, они не читаются или не подходят друг к другу
        logger.exception("Не удалось загрузить модели из папки %s", settings.model_dir)
        raise HTTPException(status_code=503, detail="Модели не загрузились") from error


def get_history(session: Annotated[Session, Depends(get_session)]) -> HistoryRepository:
    return HistoryRepository(session)


def get_history_writer(session: Annotated[Session, Depends(get_session)]) -> HistoryWriter:
    return HistoryRepository(session)


def get_stats(session: Annotated[Session, Depends(get_session)]) -> StatsRepository:
    return StatsRepository(session)
