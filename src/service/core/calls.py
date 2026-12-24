"""Замер времени ответа /forward для GET /stats."""

import logging
from collections.abc import Callable
from time import perf_counter
from typing import Annotated

from fastapi import Depends, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_current_user
from src.service.db.session import get_engine
from src.service.repositories.stats import StatsRepository
from src.service.schemas.user import CurrentUser

logger = logging.getLogger(__name__)
SaveCall = Callable[[int, float], None]


def track_call(
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Просит CallTimer записать этот вызов. Без входа сюда не доходит, без БД не записывает."""
    if settings.database_url is None:
        return
    url = settings.database_url.get_secret_value()

    def save(status_code: int, duration_ms: float) -> None:
        with Session(get_engine(url)) as session:
            StatsRepository(session).add(status_code, duration_ms)

    request.state.save_call = save


class CallTimer:
    """Измеряет время до отправки ответа. Запись в БД идёт после ответа и его не задерживает."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = scope.setdefault("state", {})
        started = perf_counter()
        status_code = 500  # останется, если приложение упало до ответа
        duration_ms: float | None = None

        async def timed_send(message: Message) -> None:
            nonlocal status_code, duration_ms
            if message["type"] == "http.response.start":
                status_code = message["status"]
                duration_ms = (perf_counter() - started) * 1000
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            save: SaveCall | None = state.get("save_call")
            if save is not None:
                if duration_ms is None:
                    duration_ms = (perf_counter() - started) * 1000
                try:
                    await run_in_threadpool(save, status_code, duration_ms)
                except Exception:  # статистика не должна ломать прогноз
                    logger.exception("Не удалось записать вызов в статистику")
