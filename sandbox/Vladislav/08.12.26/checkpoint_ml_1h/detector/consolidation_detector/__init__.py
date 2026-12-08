"""Детектор консолидаций по ключевым уровням и сборка датасета для классификации выхода (Long = 1, Short = 0).
Рабочий таймфрейм — 1H (часовые бары). Описание — checkpoint_ml_1h/docs/01_detector.md."""
__version__ = "3.2.0"

from .detector import DetectorParams, detect_zones, key_levels, HIGH_KINDS, LOW_KINDS   # noqa: F401
from .trend import daily_trend                                                          # noqa: F401
from .features import Bars, zone_features                                               # noqa: F401
