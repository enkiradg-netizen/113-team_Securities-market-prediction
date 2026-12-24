"""Запуск миграций. Адрес базы берётся из DATABASE_URL или .env, как и в сервисе."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from src.service.core.config import get_settings
from src.service.db.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

database_url = get_settings().database_url
if database_url is None:
    raise SystemExit("Не задан DATABASE_URL. Пример есть в .env.example")
url = database_url.get_secret_value()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url, poolclass=pool.NullPool).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
