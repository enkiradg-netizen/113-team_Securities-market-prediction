"""
Модели, которые предсказывают, куда цена выйдет из консолидации.

Одна строка датасета - одна консолидация. Ответ 1 означает выход вверх (Long),
0 - выход вниз (Short). Граница между обучением и тестом и параметры моделей такие же,
как в общем ноутбуке notebooks/baseline/checkpoint_ml_1h_total.ipynb.
"""

from pathlib import Path

import pandas as pd
from sklearn.base import BaseEstimator
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TRAIN_SHARE = 0.7  # первые 70% консолидаций по времени идут в обучение

# Ряды начинаются в середине ноября 2021 года. Первые недели детектору не хватает истории,
# и он подставляет в ATR, STD и размер обычной свечи значения из будущего.
# К 2022 году история уже набралась, поэтому обучение начинается с него.
TRAIN_START = pd.Timestamp("2022-01-01", tz="UTC")

# Детектор дописывает эти счётчики ложных пробоев до самого выхода из консолидации.
# В момент прогноза их итог ещё не известен, поэтому в модели их нет.
KNOWN_ONLY_AT_EXIT = ["ceil_lp", "ceil_slp", "bottom_lp", "bottom_slp"]

# Всё это известно, когда консолидация только сформировалась.
FEATURES = [
    # уровень и форма диапазона
    "level_top",
    "level_tona",
    "width_candles",
    "width_pct",
    "width_atr",
    "dur_bars",
    "bars_p1_p3",
    "bars_to_mid",
    "steps_12",
    "pre_mid_shadow_w",
    "pre_mid_close_w",
    # насколько далеко цена выходила за границы
    "ceil_max_shadow_w",
    "ceil_max_close_w",
    "bottom_max_shadow_w",
    "bottom_max_close_w",
    # где сейчас цена и как она двигалась
    "close_pos",
    "dist_from_level",
    "move_since_p1_w",
    "trend_d1",
    "move_before_p1_w",
    "atr_pct",
    "std_pct",
    # объём и сделки
    "poc_pos",
    "poc_zone",
    "vol_upper_share",
    "vol_top_third",
    "vol_bottom_third",
    "vol_rel",
    "vol_trend",
    "delta_share",
    "delta_upper",
    "delta_lower",
    "delta_price_div",
    "trade_size_trend",
    "tx_trend",
    "tx_price_div",
    # фьючерс на индекс или нет
    "is_index",
]


def load_zones(path: Path) -> pd.DataFrame:
    """Читает датасет консолидаций и добавляет признак is_index."""
    zones = pd.read_parquet(path)
    if zones["zone_id"].duplicated().any():
        raise ValueError("В датасете повторяются zone_id, сервис не поймёт, какую зону брать")
    zones["is_index"] = (zones["group"] == "indices").astype(int)
    return zones


def split_by_time(zones: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Делит консолидации по времени: первые 70% в обучение, остальные в тест.

    В обучение не идут консолидации, которые
    - сформировались до TRAIN_START, потому что в их признаках могут быть данные из будущего;
    - вышли уже после границы, иначе модель узнала бы ответ из тестового периода.
    """
    formed = zones["formed_time"]
    border = formed.quantile(TRAIN_SHARE)
    is_test = formed > border
    is_train = (formed >= TRAIN_START) & (formed <= border) & (zones["exit_time"] <= border)
    return zones[is_train], zones[is_test]


def make_models() -> dict[str, tuple[str, BaseEstimator]]:
    """
    Модели для сервиса: номер, название и сама модель.

    Параметры подобраны в общем ноутбуке. Чтобы добавить модель, достаточно новой строки здесь.
    """
    logreg = LogisticRegression(
        C=0.02,
        l1_ratio=1,
        solver="liblinear",
        max_iter=5000,
        random_state=0,
    )
    boosting = HistGradientBoostingClassifier(
        max_depth=2,
        learning_rate=0.03,
        max_iter=100,
        min_samples_leaf=30,
        l2_regularization=1.0,
        random_state=0,
    )
    return {
        "logreg-v1": ("Логистическая регрессия с L1", make_pipeline(StandardScaler(), logreg)),
        "boosting-v1": ("Градиентный бустинг", boosting),
    }
