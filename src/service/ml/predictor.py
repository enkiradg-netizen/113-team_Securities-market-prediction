"""
Прогноз выхода из консолидации по сохранённым моделям.

Файлы для сервиса готовит команда python -m src.models.train_exit_side.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from src.service.core.contracts import NotFoundError
from src.service.schemas.model import ModelsInfo
from src.service.schemas.prediction import PredictionRequest, PredictionResult


class ZonePredictor:
    """Держит в памяти модели и таблицу консолидаций и считает по ним прогноз."""

    def __init__(self, model_dir: Path) -> None:
        text = (model_dir / "models.json").read_text(encoding="utf-8")
        self.info = ModelsInfo.model_validate_json(text)
        self.models: dict[str, Any] = {
            card.model_id: joblib.load(model_dir / f"{card.model_id}.joblib")
            for card in self.info.models
        }
        self.zones = pd.read_parquet(model_dir / "zones.parquet").set_index("zone_id")
        self._check_zones()

    def _check_zones(self) -> None:
        """
        Проверяет, что таблица консолидаций подходит к моделям.

        Если не подходит, это видно сразу при загрузке, а не на первом прогнозе.
        """
        needed = {"symbol"}
        for model in self.models.values():
            needed |= set(model.feature_names_in_)
        missing = needed - set(self.zones.columns)
        if missing:
            raise ValueError(f"В zones.parquet нет столбцов: {sorted(missing)}")
        if self.zones.index.has_duplicates:
            raise ValueError("В zones.parquet повторяются zone_id")
        if self.zones["symbol"].fillna("").eq("").any():
            raise ValueError("В zones.parquet есть консолидации без symbol")
        # Пробный прогноз. Если в признаках пропуски или текст, ошибка будет здесь.
        for model in self.models.values():
            model.predict_proba(self.zones[model.feature_names_in_])

    def predict(self, request: PredictionRequest) -> PredictionResult:
        if request.model_id not in self.models:
            known = ", ".join(self.models)
            raise NotFoundError(f"Модель {request.model_id} не найдена. Доступны: {known}")
        if request.zone_id not in self.zones.index:
            days = self.info.test
            raise NotFoundError(
                f"Консолидация {request.zone_id} не найдена. Прогноз есть для тех, что "
                f"сформировались с {days.first_day:%d.%m.%Y} по {days.last_day:%d.%m.%Y}"
            )
        model = self.models[request.model_id]
        zone = self.zones.loc[[request.zone_id]]
        # Модель помнит названия и порядок признаков, на которых училась.
        probability = float(model.predict_proba(zone[model.feature_names_in_])[0, 1])
        return PredictionResult(
            model_id=request.model_id,
            zone_id=request.zone_id,
            symbol=str(zone["symbol"].iloc[0]),
            direction="long" if probability > 0.5 else "short",
            probability_long=probability,
        )


@lru_cache
def load_predictor(model_dir: Path) -> ZonePredictor:
    """Файлы читаются один раз, при первом запросе."""
    return ZonePredictor(model_dir)
