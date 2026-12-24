from pydantic import BaseModel, Field


class Stats(BaseModel):
    """Вызовы /forward всех пользователей. Запросы без входа не учитываются."""

    calls: int = Field(description="Сколько было вызовов")
    errors: int = Field(description="Сколько из них закончились ошибкой, код 400 и выше")
    p50_ms: float | None = Field(description="Медиана времени ответа. null, если вызовов не было")
    p95_ms: float | None = Field(description="95% ответов были не дольше")
    p99_ms: float | None = Field(description="99% ответов были не дольше")
