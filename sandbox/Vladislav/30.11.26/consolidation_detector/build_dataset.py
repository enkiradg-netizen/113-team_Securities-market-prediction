"""
Датасет консолидаций из файла баров инструмента (рассчитан на 15 минут).

    python -m consolidation_detector.build_dataset --input data/features/futures/ES_15min/ES_15min_features.parquet
    python consolidation_detector/build_dataset.py --input ES_15min.csv --symbol ES --out ES_consolidations.csv

Вход: parquet или csv с колонками time (UTC), open, high, low, close, volume; желательно transactions, trade_date,
atr_30, atr_30_pct, std_30_pct. Выход: одна строка на консолидацию с выходом — геометрия зоны, признаки на момент
формирования, target (Long = 1, Short = 0).
"""
import argparse, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

if __package__ in (None, ""):                       # запуск как скрипта: python consolidation_detector/build_dataset.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "consolidation_detector"
from consolidation_detector import __version__, DetectorParams, detect_zones, daily_trend, Bars, zone_features   # noqa: E402

META = ["p1_kind", "scale", "box_lo", "box_hi", "duration", "label"]          # описание зоны; остальное — признаки


def read_bars(path) -> pd.DataFrame:
    """Читает бары из .parquet или .csv (путь строкой или Path), сортирует по времени, убирает повторы."""
    path = Path(path)
    df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    need = {"time", "open", "high", "low", "close", "volume"}
    if not need <= set(df.columns):
        raise SystemExit(f"в файле нет колонок: {sorted(need - set(df.columns))}")
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def build(df: pd.DataFrame, symbol: str, params: DetectorParams | None = None, keep_open: bool = False) -> pd.DataFrame:
    trend = daily_trend(df)
    zones, funnel = detect_zones(df, params or DetectorParams(), trend)
    if not keep_open:
        zones = zones[zones.label > 0]
    bars = Bars(df, trend)
    t = df["time"]
    rows = []
    for k, z in enumerate(zones.itertuples()):
        f = zone_features(bars, z, int(z.formed_idx))
        rows.append(dict(symbol=symbol, detector_version=__version__, zone_id=f"{symbol}-{t[z.p1_idx]:%Y%m%d%H%M}",
                         p1_time=t[z.p1_idx], p2_time=t[z.p2_idx], p3_time=t[z.p3_idx], formed_time=t[z.formed_idx],
                         exit_time=t[z.exit_idx] if z.exit_idx >= 0 else pd.NaT,
                         **{m: getattr(z, m) for m in META}, **f,
                         target=(1 if z.label == 1 else 0) if z.label > 0 else np.nan))
    return pd.DataFrame(rows), funnel


def main():
    ap = argparse.ArgumentParser(description="Датасет консолидаций (детектор v%s)" % __version__)
    ap.add_argument("--input", required=True, type=Path, help="файл баров .parquet или .csv")
    ap.add_argument("--symbol", help="тикер (по умолчанию — из имени файла)")
    ap.add_argument("--out", type=Path, help="куда сохранить (.parquet или .csv); по умолчанию рядом с входным файлом")
    ap.add_argument("--keep-open", action="store_true", help="оставить консолидации без выхода (target = NaN)")
    a = ap.parse_args()
    symbol = a.symbol or a.input.stem.split("_")[0]
    t0 = time.time()
    df = read_bars(a.input)
    step = df["time"].diff().median()
    if step != pd.Timedelta(minutes=15):
        print(f"внимание: шаг баров {step}, детектор настроен на 15 минут", file=sys.stderr)
    data, funnel = build(df, symbol, keep_open=a.keep_open)
    out = a.out or a.input.with_name(f"{symbol}_consolidations_v{__version__}.parquet")
    out.parent.mkdir(parents=True, exist_ok=True)
    (data.to_parquet if out.suffix == ".parquet" else lambda p: data.to_csv(p, index=False))(out)
    months = (df["time"].iloc[-1] - df["time"].iloc[0]).days / 30.44
    print(f"{symbol}: {len(df):,} баров {df['time'].iloc[0]:%d.%m.%Y}–{df['time'].iloc[-1]:%d.%m.%Y} → "
          f"{len(data)} консолидаций ({len(data)/months:.1f} в месяц), Long {data.target.mean():.0%}, "
          f"признаков {len(data.columns) - 15}; {time.time()-t0:.0f} с\nсохранено: {out}")


if __name__ == "__main__":
    main()
