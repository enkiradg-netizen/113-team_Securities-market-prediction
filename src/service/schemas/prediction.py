from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PredictionRequest(BaseModel):
    """Модель и сформированная консолидация на часовом графике."""

    model_config = ConfigDict(extra="forbid")

    model_id: Identifier = Field(examples=["logreg-v1"])
    zone_id: Identifier = Field(examples=["ZC-202609291200"])


class PredictionResult(BaseModel):
    model_id: Identifier
    zone_id: Identifier
    symbol: Identifier
    direction: Literal["long", "short"]
    probability_long: float = Field(ge=0, le=1, description="Вероятность выхода вверх")
