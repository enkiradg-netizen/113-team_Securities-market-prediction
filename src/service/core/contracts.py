from typing import Protocol

from src.service.schemas.prediction import PredictionRequest, PredictionResult


class NotFoundError(Exception):
    """Такой модели или консолидации нет. Маршрут отвечает на это 404."""


class Predictor(Protocol):
    def predict(self, request: PredictionRequest) -> PredictionResult: ...


class HistoryWriter(Protocol):
    def save(self, user_id: int, result: PredictionResult) -> None: ...
