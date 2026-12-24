from datetime import date

from pydantic import BaseModel, Field

from src.service.schemas.prediction import Identifier


class Period(BaseModel):
    zones: int = Field(description="Сколько консолидаций")
    first_day: date
    last_day: date


class ModelCard(BaseModel):
    model_id: Identifier
    name: str
    features: int = Field(description="Сколько признаков использует модель")
    roc_auc: float = Field(description="ROC-AUC на тесте")
    log_loss: float = Field(description="Log loss на тесте")


class ModelsInfo(BaseModel):
    """Описание моделей из artifacts/models.json."""

    train: Period
    test: Period
    rule_roc_auc: float = Field(
        description="ROC-AUC простого правила: чем выше цена в диапазоне, тем вероятнее Long"
    )
    models: list[ModelCard] = Field(min_length=1)
