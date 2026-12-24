from typing import Literal

from pydantic import BaseModel

from src.service.schemas.model import ModelsInfo


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ServiceInfo(BaseModel):
    name: str
    version: str
    description: str
    models: ModelsInfo
