from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.service.core.dependencies import get_current_user, get_history
from src.service.repositories.history import HistoryRepository
from src.service.schemas.history import DeletedHistory, HistoryFilter, HistoryItem, HistoryPage
from src.service.schemas.user import CurrentUser

router = APIRouter(
    tags=["history"],
    responses={
        401: {"description": "Требуется Bearer-токен"},
        503: {"description": "Авторизация или база данных недоступны"},
    },
)


@router.get("/history", summary="Посмотреть свои прогнозы, новые сверху")
def read_history(
    query: Annotated[HistoryFilter, Query()],
    user: Annotated[CurrentUser, Depends(get_current_user)],
    history: Annotated[HistoryRepository, Depends(get_history)],
) -> HistoryPage:
    total, rows = history.find(user.id, query)
    return HistoryPage(
        total=total,
        limit=query.limit,
        offset=query.offset,
        items=[HistoryItem.model_validate(row) for row in rows],
    )


@router.delete("/history", summary="Удалить все свои прогнозы")
def delete_history(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    history: Annotated[HistoryRepository, Depends(get_history)],
) -> DeletedHistory:
    return DeletedHistory(deleted=history.delete_all(user.id))
