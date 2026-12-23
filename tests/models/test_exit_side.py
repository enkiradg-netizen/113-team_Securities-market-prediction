import importlib
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from src.models.exit_side import (
    FEATURES,
    KNOWN_ONLY_AT_EXIT,
    TRAIN_START,
    load_zones,
    split_by_time,
)
from src.models.train_exit_side import DATASET

ROOT = Path(__file__).parents[2]
DETECTOR = ROOT / "sandbox/Vladislav/08.12.26/checkpoint_ml_1h"


@pytest.fixture(scope="module")
def dataset() -> pd.DataFrame:
    return load_zones(ROOT / DATASET)


@pytest.fixture
def detector(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Код, которым собран датасет. Он лежит в песочнице, поэтому путь к нему добавляется здесь."""
    monkeypatch.syspath_prepend(DETECTOR / "detector")
    return importlib.import_module("consolidation_detector.build_dataset")


def test_split_does_not_use_future_answers() -> None:
    formed = pd.Series(pd.date_range("2026-01-01 00:00", periods=10, freq="D", tz="UTC"))
    exits = pd.Series(pd.date_range("2026-01-01 05:00", periods=10, freq="D", tz="UTC"))
    exits[2] = formed[9]  # началась давно, а вышла уже в тестовом периоде
    train, test = split_by_time(pd.DataFrame({"formed_time": formed, "exit_time": exits}))
    assert list(train.index) == [0, 1, 3, 4, 5, 6]
    assert list(test.index) == [7, 8, 9]
    assert train["exit_time"].max() < test["formed_time"].min()


def test_features_are_known_when_zone_is_formed() -> None:
    assert len(FEATURES) == len(set(FEATURES)) == 37
    assert not set(FEATURES) & {*KNOWN_ONLY_AT_EXIT, "target", "label", "exit_time", "duration"}


# Первая консолидация RTY, которая идёт в обучение, и одна из тех, по которым отвечает сервис.
@pytest.mark.parametrize("zone_id", ["RTY-202201132000", "RTY-202602160900"])
def test_feature_values_do_not_depend_on_future_bars(
    detector: Any, dataset: pd.DataFrame, zone_id: str
) -> None:
    zone = dataset[dataset["zone_id"] == zone_id].reset_index(drop=True)
    bars = detector.read_bars(DETECTOR / "datasets/continuous/RTY_1hour_continuous.parquet")
    future = bars["time"] > zone["formed_time"].iloc[0]
    changed = bars.copy()
    changed.loc[future, ["open", "close"]] *= 2
    changed.loc[future, "high"] *= 3  # low прежний, поэтому и размах баров стал другим
    changed.loc[future, ["volume", "transactions"]] *= 3

    names = [name for name in FEATURES if name != "is_index"]  # is_index добавляет load_zones
    for series in (bars, bars[~future], changed):
        found, _ = detector.build(series, "RTY", keep_open=True)
        found = found[found["zone_id"] == zone_id].reset_index(drop=True)
        pd.testing.assert_frame_equal(found[names], zone[names], check_dtype=False)


def test_zone_without_enough_history_is_not_in_training(dataset: pd.DataFrame) -> None:
    train, _ = split_by_time(dataset)
    assert train["formed_time"].min() >= TRAIN_START
    # Эта сформировалась на третий день ряда, и std_pct для неё взят из будущего.
    early = "RTY-202111160100"
    assert early in set(dataset["zone_id"])
    assert early not in set(train["zone_id"])


def test_dataset_with_repeated_zones_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "zones.parquet"
    pd.DataFrame({"zone_id": ["CL-1", "CL-1"], "group": ["energy", "energy"]}).to_parquet(path)
    with pytest.raises(ValueError, match="zone_id"):
        load_zones(path)
