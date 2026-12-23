from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.service.core.dependencies import get_predictor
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
