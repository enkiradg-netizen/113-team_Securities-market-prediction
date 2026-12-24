# Как запустить каркас FastAPI

Нужны uv и Python 3.13. Из корня репозитория выполните

```bash
uv sync --locked
uv run python -m uvicorn src.service.main:app --reload
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для просмотра схем не нужны БД, модель или `.env`. В Swagger видны `POST /forward`, `GET /history`, `DELETE /history` и `GET /stats`. Остальные маршруты появятся, когда их добавят в роутеры.

## Как проверить прогноз

```bash
curl -i http://127.0.0.1:8000/forward \
  -H 'Content-Type: application/json' \
  -d '{"model_id":"logreg-v1","zone_id":"ZC-202609291200"}'
```

Без токена ожидается `401`. С заголовком `Authorization: Bearer <токен>` пока приходит `503`, потому что `get_current_user` ещё заглушка. То же самое у `/history` и `/stats`. В тестах вход подменяется. Проверка JWT и получение токена через `POST /auth/token` появятся в ветке `sasha/auth`.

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

`probability_long` всегда означает вероятность выхода вверх. Идентификатор зоны взят из общего датасета. Прогноз в примере условный, его возвращает заглушка из теста. Клиент передаёт только два идентификатора. Пользователя определяет авторизация.

## Какие модели подключены

| `model_id` | Модель | ROC-AUC на тесте |
|---|---|---|
| `logreg-v1` | Логистическая регрессия с L1 | 0.663 |
| `boosting-v1` | Градиентный бустинг | 0.665 |

Обе модели и их параметры взяты из [общего ноутбука](../notebooks/baseline/checkpoint_ml_1h_total.ipynb). Сравнивать их нужно не с 0.5, а с простым правилом «чем выше цена в диапазоне, тем вероятнее Long». Оно даёт 0.663.

Признаков 37, а не 41, как в ноутбуке. Четыре счётчика ложных пробоев детектор дописывает до самого выхода, поэтому в момент прогноза они ещё не известны.

Обучение начинается с 2022 года. Ряды идут с середины ноября 2021 года, и первые недели детектору не хватает истории. Он подставляет в ATR, STD и размер обычной свечи значения из будущего. Поэтому 236 самых ранних консолидаций в обучение не идут.

Сервис отвечает по 2735 консолидациям, которые сформировались с 17.04.2025 по 30.09.2026. Это тестовый период. На более старых модели учились, поэтому по ним сервис отвечает `404`.

Для показа подойдут `CL-202608302200` и `ES-202609080800`. По первой `logreg-v1` ждёт выход вверх с вероятностью 0.81, по второй выход вниз, вероятность Long там 0.18. Готовый запрос с ответом для тестов лежит в [forward_example.json](../tests/service/forward_example.json), вероятность в нём округлена до 4 знаков.

Файлы моделей лежат в папке `artifacts`. Если поменялись параметры моделей, пересоберите файлы и перезапустите сервис. Другой датасет можно передать через `--data`.

```bash
uv run python -m src.models.train_exit_side
```

Тесты моделей лежат в `tests/models`. Они запускаются вместе с остальными командой `uv run python -m pytest -q`.

Для направления 3. В `/info` и `/health` подключите `Depends(get_predictor)`. Описание моделей лежит в его поле `info`, это готовая схема `ModelsInfo`. Если модели не загрузились, ответ будет `503`. В Docker-образ нужно положить папку `artifacts`.

## База данных

Нужен PostgreSQL. Для разработки его проще запустить в контейнере

```bash
docker run -d --name apollo-dev-db -p 127.0.0.1:5433:5432 \
  -e POSTGRES_USER=apollo -e POSTGRES_PASSWORD=apollo -e POSTGRES_DB=apollo postgres:17
```

Впишите адрес в `.env` и создайте таблицы

```bash
DATABASE_URL=postgresql+psycopg://apollo:apollo@localhost:5433/apollo
```

```bash
uv run alembic upgrade head
```

Прогнозы заранее загружать не нужно, они появляются после `/forward`. Пользователей добавляет часть с авторизацией.

| Таблица | Что хранит |
|---|---|
| `users` | имя и хеш пароля |
| `predictions` | прогнозы пользователей, их показывает `GET /history` |
| `forward_calls` | код и время ответа каждого вызова `/forward`, по ним считается `GET /stats` |

- `GET /history` возвращает свои прогнозы, новые сверху. Есть фильтры `model_id`, `symbol`, `direction` и страницы через `limit` и `offset`. Например, `/history?model_id=logreg-v1&limit=10&offset=10`.
- `DELETE /history` удаляет все свои прогнозы, чужие не трогает. Статистика при этом не меняется. Фильтров нет, с любым параметром в адресе ответ `422` и ничего не удаляется.
- `GET /stats` считает вызовы `/forward` всех пользователей. В `errors` попадают ответы с кодом 400 и выше: неизвестная модель или зона (`404`), неверные поля (`422`, например тело `{}`), сбой сервиса.
- В `/stats` не попадают запросы без входа и запросы с некорректным JSON (например, тело `{`). Такой JSON отклоняется с кодом `422` ещё до начала учёта.

### Как запрос проходит через сервис

Пример для `GET /history?symbol=CL&limit=10`

1. Маршрут `read_history` в `api/history.py` описывает, что ему нужно. Остальное собирает FastAPI через `Depends`.
2. `get_current_user` проверяет токен и возвращает пользователя. Без токена ответ `401`, до базы запрос не доходит.
3. Схема `HistoryFilter` из `schemas/history.py` проверяет параметры. При `limit=0` ответ `422`.
4. `get_session` из `db/session.py` открывает сессию базы, `get_history` передаёт её в `HistoryRepository`. После ответа сессия закрывается.
5. `HistoryRepository.find` из `repositories/history.py` выбирает записи этого пользователя: сначала фильтр, потом сортировка по `id`, потом страница.
6. Маршрут складывает строки таблицы в схему `HistoryPage`, и FastAPI отдаёт её в JSON.

Маршруты не пишут запросы к базе сами, а репозитории ничего не знают про HTTP. Поэтому в тестах можно подменить вход или модель и не трогать остальное.

Если таблицы в `db/models.py` поменялись, создайте миграцию и прочитайте её перед применением

```bash
uv run alembic revision --autogenerate -m "что изменилось"
```

Тесты истории и статистики работают на настоящем PostgreSQL. Они создают отдельную временную базу, ваши данные не затрагивают. Без `TEST_DATABASE_URL` эти тесты пропускаются.

```bash
TEST_DATABASE_URL=postgresql+psycopg://apollo:apollo@localhost:5433/postgres uv run python -m pytest -q
```

**Для авторизации.** Пользователи лежат в `UserRepository` из `repositories/users.py`. Методы `get(user_id)`, `get_by_username(username)` и `create(username, password_hash)`. Если имя занято, `create` вызывает `UserExistsError`. Сессию передавайте через `Depends(get_session)`.

**Для Docker Compose.** Перед запуском сервиса выполните `alembic upgrade head` в том же образе. В `DATABASE_URL` вместо `localhost` укажите имя сервиса БД и порт 5432. Начало адреса должно быть `postgresql+psycopg://`.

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
