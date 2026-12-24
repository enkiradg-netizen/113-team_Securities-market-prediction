from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.service.core.dependencies import get_predictor, get_signing_key
from src.service.db.session import get_session
from src.service.ml.predictor import ZonePredictor
from src.service.schemas.system import HealthResponse, ServiceInfo

router = APIRouter(tags=["system"])


@router.get(
    "/info",
    response_model=ServiceInfo,
    responses={503: {"description": "Модели недоступны"}},
)
def info(
    request: Request,
    predictor: Annotated[ZonePredictor, Depends(get_predictor)],
) -> ServiceInfo:
    return ServiceInfo(
        name=request.app.title,
        version=request.app.version,
        description=request.app.description,
        models=predictor.info,
    )


@router.get(
    "/health",
    summary="Проверить готовность авторизации, моделей и базы данных",
    dependencies=[Depends(get_signing_key), Depends(get_predictor)],
    responses={503: {"description": "Не настроен ключ JWT, недоступны модели или база данных"}},
)
def health(session: Annotated[Session, Depends(get_session)]) -> HealthResponse:
    session.execute(text("SELECT 1"))
    return HealthResponse(status="ok")
