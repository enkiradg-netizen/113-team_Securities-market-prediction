from fastapi import FastAPI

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
    return app


app = create_app()
