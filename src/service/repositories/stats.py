from typing import Any

from sqlalchemy import WithinGroup, func, select
from sqlalchemy.orm import Session

from src.service.db.models import ForwardCall
from src.service.schemas.stats import Stats


class StatsRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, status_code: int, duration_ms: float) -> None:
        self.session.add(ForwardCall(status_code=status_code, duration_ms=duration_ms))
        self.session.commit()

    def summary(self) -> Stats:
        def quantile(share: float) -> WithinGroup[Any]:
            return func.percentile_cont(share).within_group(ForwardCall.duration_ms)

        row = self.session.execute(
            select(
                func.count(ForwardCall.id),
                func.count(ForwardCall.id).filter(ForwardCall.status_code >= 400),
                quantile(0.5),
                quantile(0.95),
                quantile(0.99),
            )
        ).one()
        calls, errors, p50, p95, p99 = row
        return Stats(calls=calls, errors=errors, p50_ms=p50, p95_ms=p95, p99_ms=p99)
