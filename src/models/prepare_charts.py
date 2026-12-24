"""Готовит для Streamlit часовые свечи до момента прогноза включительно."""

import argparse
from math import isclose
from pathlib import Path

import pandas as pd

from src.models.train_exit_side import DATASET, OUT_DIR

CONTEXT_BARS = 24
COLUMNS = ["time", "open", "high", "low", "close"]


def prepare_charts(continuous: Path, dataset: Path, artifacts: Path) -> None:
    catalog = pd.read_parquet(artifacts / "zones.parquet")
    bounds = pd.read_parquet(
        dataset, columns=["zone_id", "symbol", "formed_time", "p1_time", "box_lo", "box_hi"]
    )
    zones = catalog.merge(
        bounds, on=["zone_id", "symbol", "formed_time"], how="left", validate="one_to_one"
    )
    windows = []
    for symbol, group in zones.groupby("symbol"):
        bars = pd.read_parquet(continuous / f"{symbol}_1hour_continuous.parquet", columns=COLUMNS)
        # Повторяющиеся часы на стыках сессий обрабатываем так же, как детектор.
        bars = bars.sort_values("time").drop_duplicates("time").set_index("time")
        for _, zone in group.iterrows():
            start, end = bars.index.get_indexer(pd.Index([zone.p1_time, zone.formed_time]))
            if start < 0 or end < start or end - start != zone.dur_bars:
                raise ValueError(f"{zone.zone_id}: не совпали часы зоны")
            close = zone.box_lo + zone.close_pos * (zone.box_hi - zone.box_lo)
            if not isclose(bars["close"].iloc[end], close):
                raise ValueError(f"{zone.zone_id}: не совпала цена закрытия")
            window = bars.iloc[max(0, start - CONTEXT_BARS) : end + 1].reset_index()
            windows.append(
                window.assign(
                    zone_id=zone.zone_id,
                    p1_time=zone.p1_time,
                    box_lo=zone.box_lo,
                    box_hi=zone.box_hi,
                )
            )
    # Соседние зоны в одном блоке Parquet ускоряют чтение по zone_id.
    charts = pd.concat(windows, ignore_index=True).sort_values(["zone_id", "time"])
    charts.to_parquet(
        artifacts / "charts.parquet", index=False, compression="zstd", row_group_size=4096
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("continuous", type=Path, help="Склеенные ряды детектора 3.2")
    parser.add_argument("--data", type=Path, default=DATASET)
    parser.add_argument("--artifacts", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    prepare_charts(args.continuous, args.data, args.artifacts)
