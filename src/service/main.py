import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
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

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        if request.scope.get("endpoint") not in (auth.register, auth.login):
            return await request_validation_exception_handler(request, error)
        # При ошибке input может содержать пароль или всё тело регистрации.
        details = [{key: item[key] for key in ("loc", "msg", "type")} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    return app


app = create_app()
