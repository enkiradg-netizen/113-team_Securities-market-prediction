from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.service.api import auth, forward, history, stats, system


def create_app() -> FastAPI:
    """Создать отдельный экземпляр сервиса для запуска или теста."""
    app = FastAPI(
        title="Project Apollo API",
        description="Прогноз направления выхода из консолидации на часовом графике фьючерса.",
        version="0.1.0",
    )
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(forward.router)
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
