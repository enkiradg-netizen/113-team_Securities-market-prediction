# Как запустить каркас FastAPI

Нужны uv и Python 3.13. Из корня репозитория выполните

```bash
uv sync --locked
uv run python -m uvicorn src.service.main:app --reload
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для просмотра схем не нужны БД, модель или `.env`. В каркасе виден только `POST /forward`. Остальные роутеры появятся в Swagger, когда в них добавят маршруты.

## Как проверить прогноз

```bash
curl -i http://127.0.0.1:8000/forward \
  -H 'Content-Type: application/json' \
  -d '{"model_id":"logreg-v1","zone_id":"ZC-202609291200"}'
```

Без токена ожидается `401`. С заголовком `Authorization: Bearer <токен>` каркас вернёт `503`, пока не подключены JWT, модель и БД. Получение токена через `POST /auth/token` появится в ветке `sasha/auth`.

Для проверки успешного запроса без внешних сервисов запустите

```bash
uv run python -m pytest tests/service/test_dependencies.py -v
```

[Тест](../tests/service/test_dependencies.py) создаёт приложение через `create_app()` и подставляет зависимости через `app.dependency_overrides` только для этого экземпляра. Пример тестового ответа

```json
{
  "model_id": "logreg-v1",
  "zone_id": "ZC-202609291200",
  "symbol": "ZC",
  "direction": "short",
  "probability_long": 0.25
}
```

`probability_long` всегда означает вероятность выхода вверх. Идентификатор зоны взят из общего датасета. Название модели и числа в примере условные. Клиент передаёт только два идентификатора. Пользователя определяет авторизация.

## Где подключить свою часть

Пути указаны относительно [src/service](../src/service). В [core/contracts.py](../src/service/core/contracts.py) описаны методы, которые вызывает [маршрут](../src/service/api/forward.py). В [core/dependencies.py](../src/service/core/dependencies.py) каждое направление заменяет только свою функцию.

| Ветка | Что подключить |
|---|---|
| `base/inference` | В `ml/` подготовить модель из [ноутбука](../notebooks/baseline/checkpoint_ml_1h_total.ipynb). Через `get_predictor` вернуть объект с методом `predict(request: PredictionRequest) -> PredictionResult`. Для неизвестной зоны или модели предусмотреть 404. |
| `base/db-history` | В `db/session.py` реализовать `get_session` с закрытием сессии. Передать её через `Depends` в `get_history_writer`. Метод `save(user_id: int, result: PredictionResult) -> None` вызывается уже в `/forward`. Повторно записывать прогноз не нужно. Добавить маршруты в `api/history.py` и `api/stats.py`. |
| `base/docker-tests` | Добавить `/info` и `/health` в `api/system.py`. В контейнере запускать приложение из корня с каталогом `src/`. Общие тесты поместить в `tests/service/`. |
| `sasha/auth` | Добавить выдачу токена в `api/auth.py`. В `get_current_user` проверить токен, найти пользователя и вернуть `CurrentUser(id, username)` без пароля и его хеша. |

Когда вашему компоненту понадобятся настройки, подключите `get_settings` из `core/config.py` через `Depends(get_settings)`. Функция читает переменные окружения и корневой `.env`. Добавьте нужные ключи из [шаблона](../.env.example), сохранив существующие значения. Реальные секреты в Git не добавляйте.

В [командной инструкции](../CHECKPOINT_4.md) описаны ветки, проверки и порядок сдачи.
