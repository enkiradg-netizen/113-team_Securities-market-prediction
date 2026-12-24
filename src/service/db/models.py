"""Таблицы сервиса. После изменений здесь нужна новая миграция Alembic."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, MetaData, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    # Одинаковые имена ограничений нужны, чтобы миграции могли их менять и удалять.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    """Прогноз, который получил пользователь."""

    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint("direction IN ('long', 'short')", name="direction"),
        CheckConstraint("probability_long BETWEEN 0 AND 1", name="probability_long"),
        # История всегда читается по пользователю и сортируется по id.
        Index(None, "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    model_id: Mapped[str]
    zone_id: Mapped[str]
    symbol: Mapped[str]
    direction: Mapped[str]
    probability_long: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ForwardCall(Base):
    """
    Вызов /forward и время ответа.

    Хранится отдельно от прогнозов: удаление истории не меняет статистику,
    а вызовы с ошибкой в историю не попадают.
    """

    __tablename__ = "forward_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    status_code: Mapped[int]
    duration_ms: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
