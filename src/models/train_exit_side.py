"""
Обучает модели выхода из консолидации и готовит файлы для сервиса.

Запуск из корня проекта:
    python -m src.models.train_exit_side

Результат в папке artifacts:
    <model_id>.joblib - модель вместе с предобработкой
    models.json       - какие есть модели, на чём обучены и какое у них качество
    zones.parquet     - консолидации тестового периода с признаками, без ответа

В сервис идут только консолидации тестового периода. На более старых модели
учились, и прогноз по ним выглядел бы лучше, чем он есть на самом деле.
"""

import argparse
import json
from pathlib import Path
from typing import TypedDict

import joblib
import pandas as pd
from sklearn.base import BaseEstimator
from sklearn.metrics import log_loss, roc_auc_score

from src.models.exit_side import FEATURES, load_zones, make_models, split_by_time

DATASET = Path("sandbox/Vladislav/10.12.26/datasets/total_1hour_consolidations_v3.2.parquet")
OUT_DIR = Path("artifacts")


class Period(TypedDict):
    zones: int
    first_day: str
    last_day: str


def period(zones: pd.DataFrame) -> Period:
    """Сколько консолидаций в выборке и за какие даты."""
    formed = zones["formed_time"]
    return {
        "zones": len(zones),
        "first_day": f"{formed.min():%Y-%m-%d}",
        "last_day": f"{formed.max():%Y-%m-%d}",
    }


def quality(model: BaseEstimator, test_zones: pd.DataFrame) -> dict[str, float]:
    """Качество модели на тесте."""
    answer = test_zones["target"]
    probability = model.predict_proba(test_zones[FEATURES])[:, 1]
    return {
        "roc_auc": round(roc_auc_score(answer, probability), 4),
        "log_loss": round(log_loss(answer, probability), 4),
    }


def train(dataset: Path, out_dir: Path) -> None:
    train_zones, test_zones = split_by_time(load_zones(dataset))
    out_dir.mkdir(parents=True, exist_ok=True)

    cards = []
    for model_id, (name, model) in make_models().items():
        model.fit(train_zones[FEATURES], train_zones["target"])
        joblib.dump(model, out_dir / f"{model_id}.joblib")
        scores = quality(model, test_zones)
        cards.append({"model_id": model_id, "name": name, "features": len(FEATURES), **scores})
        print(f"{model_id}: ROC-AUC {scores['roc_auc']}, log loss {scores['log_loss']}")

    # Простое правило для сравнения: чем выше цена в диапазоне, тем вероятнее Long.
    rule = round(roc_auc_score(test_zones["target"], test_zones["close_pos"]), 4)
    print(f"правило по положению цены: ROC-AUC {rule}")

    info = {
        "train": period(train_zones),
        "test": period(test_zones),
        "rule_roc_auc": rule,
        "models": cards,
    }
    text = json.dumps(info, ensure_ascii=False, indent=2)
    (out_dir / "models.json").write_text(text + "\n", encoding="utf-8")
    columns = ["zone_id", "symbol", "formed_time", *FEATURES]
    test_zones[columns].to_parquet(out_dir / "zones.parquet", index=False)
    print(f"консолидаций: в обучении {len(train_zones)}, в сервисе {len(test_zones)}")
    print(f"файлы сохранены в {out_dir}/")


def main() -> None:
    parser = argparse.ArgumentParser(description="Обучение моделей выхода из консолидации.")
    parser.add_argument("--data", type=Path, default=DATASET, help="датасет консолидаций")
    parser.add_argument("--out", type=Path, default=OUT_DIR, help="папка для файлов сервиса")
    args = parser.parse_args()
    train(args.data, args.out)


if __name__ == "__main__":
    main()
