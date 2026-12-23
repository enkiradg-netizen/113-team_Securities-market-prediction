from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.service.core.dependencies import get_predictor
from src.service.db.session import get_session
from src.service.ml.predictor import ZonePredictor
from src.service.schemas.system import ServiceInfo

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
    responses={503: {"description": "Сервис недоступен"}},
)
def health(
    predictor: Annotated[ZonePredictor, Depends(get_predictor)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
