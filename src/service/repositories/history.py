from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from src.service.db.models import Prediction
from src.service.schemas.history import HistoryFilter
from src.service.schemas.prediction import PredictionResult


class HistoryRepository:
    """Прогнозы одного пользователя. Каждый метод требует user_id, чужие записи не видны."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, user_id: int, result: PredictionResult) -> None:
        self.session.add(Prediction(user_id=user_id, **result.model_dump()))
        self.session.commit()

    def find(self, user_id: int, query: HistoryFilter) -> tuple[int, Sequence[Prediction]]:
        """Сколько всего записей подходит под фильтр и одна страница, новые сверху."""
        conditions = [Prediction.user_id == user_id]
        if query.model_id is not None:
            conditions.append(Prediction.model_id == query.model_id)
        if query.symbol is not None:
            conditions.append(Prediction.symbol == query.symbol)
        if query.direction is not None:
            conditions.append(Prediction.direction == query.direction)

        total = self.session.scalar(select(func.count(Prediction.id)).where(*conditions)) or 0
        page = (
            select(Prediction)
            .where(*conditions)
            .order_by(Prediction.id.desc())
            .limit(query.limit)
            .offset(query.offset)
        )
        return total, self.session.scalars(page).all()

    def delete_all(self, user_id: int) -> int:
        deleted = self.session.scalars(
            delete(Prediction).where(Prediction.user_id == user_id).returning(Prediction.id)
        ).all()
        self.session.commit()
        return len(deleted)
