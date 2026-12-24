from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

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


@router.delete(
    "/history",
    summary="Удалить все свои прогнозы",
    responses={422: {"description": "Параметры запроса не поддерживаются"}},
)
def delete_history(
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    history: Annotated[HistoryRepository, Depends(get_history)],
) -> DeletedHistory:
    if request.query_params:  # иначе запрос с фильтром удалил бы всю историю
        raise HTTPException(
            status_code=422,
            detail="DELETE /history удаляет всю историю и не принимает параметры",
        )
    return DeletedHistory(deleted=history.delete_all(user.id))
