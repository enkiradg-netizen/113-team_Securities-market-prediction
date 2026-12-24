from typing import Annotated

from fastapi import APIRouter, Depends

from src.service.core.dependencies import get_current_user, get_stats
from src.service.repositories.stats import StatsRepository
from src.service.schemas.stats import Stats

router = APIRouter(tags=["stats"])


@router.get(
    "/stats",
    summary="Число вызовов /forward и время ответа",
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Требуется Bearer-токен"},
        503: {"description": "Авторизация или база данных недоступны"},
    },
)
def read_stats(stats: Annotated[StatsRepository, Depends(get_stats)]) -> Stats:
    return stats.summary()
