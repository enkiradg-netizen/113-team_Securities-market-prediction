from pathlib import Path

import pandas as pd
import pytest

from src.models.exit_side import FEATURES, KNOWN_ONLY_AT_EXIT, load_zones, split_by_time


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


def test_dataset_with_repeated_zones_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "zones.parquet"
    pd.DataFrame({"zone_id": ["CL-1", "CL-1"], "group": ["energy", "energy"]}).to_parquet(path)
    with pytest.raises(ValueError, match="zone_id"):
        load_zones(path)
