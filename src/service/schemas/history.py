from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.service.schemas.prediction import PredictionResult

FilterValue = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[\w.-]+$")]


class HistoryFilter(BaseModel):
    """Параметры GET /history. Сначала применяются фильтры, потом limit и offset."""

    model_config = ConfigDict(extra="forbid")

    model_id: FilterValue | None = Field(default=None, examples=["logreg-v1"])
    symbol: FilterValue | None = Field(default=None, examples=["CL"])
    direction: Literal["long", "short"] | None = None
    limit: int = Field(default=20, ge=1, le=100, description="Сколько записей вернуть")
    offset: int = Field(default=0, ge=0, le=2**31 - 1, description="Сколько записей пропустить")


class HistoryItem(PredictionResult):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class HistoryPage(BaseModel):
    total: int = Field(description="Сколько всего записей подходит под фильтр")
    limit: int
    offset: int
    items: list[HistoryItem]


class DeletedHistory(BaseModel):
    deleted: int = Field(description="Сколько записей удалено")
