from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from src.service.core.contracts import HistoryWriter, NotFoundError, Predictor
from src.service.core.dependencies import get_current_user, get_history_writer, get_predictor
from src.service.schemas.prediction import PredictionRequest, PredictionResult
from src.service.schemas.user import CurrentUser

router = APIRouter(tags=["forward"])


@router.post(
    "/forward",
    summary="Получить прогноз направления выхода из консолидации",
    responses={
        401: {"description": "Требуется Bearer-токен"},
        404: {"description": "Модель или консолидация не найдена"},
        503: {"description": "Авторизация, модель или хранилище недоступны"},
    },
)
def forward(
    request: PredictionRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    predictor: Annotated[Predictor, Depends(get_predictor)],
    history: Annotated[HistoryWriter, Depends(get_history_writer)],
) -> PredictionResult:
    try:
        result = predictor.predict(request)
    except NotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    history.save(user.id, result)
    return result
