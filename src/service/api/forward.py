from typing import Annotated

from fastapi import APIRouter, Depends

from src.service.core.contracts import HistoryWriter, Predictor
from src.service.core.dependencies import get_current_user, get_history_writer, get_predictor
from src.service.schemas.prediction import PredictionRequest, PredictionResult
from src.service.schemas.user import CurrentUser

router = APIRouter(tags=["forward"])


@router.post(
    "/forward",
    summary="Получить прогноз направления выхода из консолидации",
    responses={
        401: {"description": "Требуется Bearer-токен"},
        503: {"description": "Авторизация, модель или хранилище недоступны"},
    },
)
def forward(
    request: PredictionRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    predictor: Annotated[Predictor, Depends(get_predictor)],
    history: Annotated[HistoryWriter, Depends(get_history_writer)],
) -> PredictionResult:
    result = predictor.predict(request)
    history.save(user.id, result)
    return result
