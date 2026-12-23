import logging

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from src.service.api import auth, forward, history, stats, system
from src.service.core.calls import CallTimer, track_call

logger = logging.getLogger(__name__)


def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.error("База данных недоступна: %s", error)
    return JSONResponse(status_code=503, content={"detail": "База данных недоступна"})


def create_app() -> FastAPI:
    """Создать отдельный экземпляр сервиса для запуска или теста."""
    app = FastAPI(
        title="Project Apollo API",
        description="Прогноз направления выхода из консолидации на часовом графике фьючерса.",
        version="0.1.0",
    )
    app.add_middleware(CallTimer)
    app.add_exception_handler(OperationalError, database_unavailable)
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(forward.router, dependencies=[Depends(track_call)])
    app.include_router(history.router)
    app.include_router(stats.router)
    return app


app = create_app()
