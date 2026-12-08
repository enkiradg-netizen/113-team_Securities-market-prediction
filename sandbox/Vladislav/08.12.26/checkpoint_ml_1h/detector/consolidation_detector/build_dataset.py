"""
Датасет консолидаций из готового склеенного ряда 1H одного фьючерса.

Обычно этот модуль вызывается из detector/prepare_dataset.py (склейка контрактов + датасет).
Отдельно — если склеенный ряд уже есть (запуск из папки checkpoint_ml_1h):

    python detector/consolidation_detector/build_dataset.py --input ES_1hour_continuous.parquet --symbol ES \
           --out datasets/ES_1hour_consolidations_v3.2.parquet

Вход: parquet или csv с колонками time (UTC), open, high, low, close, volume; желательно transactions и
trade_date (торговая дата сессии). Выход: одна строка на консолидацию с выходом — геометрия зоны, 41 признак
на момент формирования, target (Long = 1, Short = 0).
"""
import argparse, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

if __package__ in (None, ""):                       # запуск как скрипта
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "consolidation_detector"
from consolidation_detector import __version__, DetectorParams, detect_zones, daily_trend, Bars, zone_features   # noqa: E402

META = ["p1_kind", "scale", "box_lo", "box_hi", "duration", "label"]          # описание зоны; остальное — признаки
TIMEFRAME = "1hour"


def read_bars(path) -> pd.DataFrame:
    """Читает бары из .parquet или .csv, сортирует по времени, убирает повторы."""
    path = Path(path)
    df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    need = {"time", "open", "high", "low", "close", "volume"}
    if not need <= set(df.columns):
        raise SystemExit(f"в файле нет колонок: {sorted(need - set(df.columns))}")
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def build(df: pd.DataFrame, symbol: str, params: DetectorParams | None = None, keep_open: bool = False):
    """Консолидации и признаки на момент формирования. Возвращает (датасет, воронку отбора детектора)."""
    trend = daily_trend(df)
    zones, funnel = detect_zones(df, params or DetectorParams(), trend)
    if not keep_open:
        zones = zones[zones.label > 0]
    bars = Bars(df, trend)
    t = df["time"]
    rows = []
    for z in zones.itertuples():
        f = zone_features(bars, z, int(z.formed_idx))
        rows.append(dict(symbol=symbol, timeframe=TIMEFRAME, detector_version=__version__,
                         zone_id=f"{symbol}-{t[z.p1_idx]:%Y%m%d%H%M}",
                         p1_time=t[z.p1_idx], p2_time=t[z.p2_idx], p3_time=t[z.p3_idx], formed_time=t[z.formed_idx],
                         exit_time=t[z.exit_idx] if z.exit_idx >= 0 else pd.NaT,
                         **{m: getattr(z, m) for m in META}, **f,
                         target=(1 if z.label == 1 else 0) if z.label > 0 else np.nan))
    return pd.DataFrame(rows), funnel


def main():
    ap = argparse.ArgumentParser(description="Датасет консолидаций 1H (детектор v%s)" % __version__)
    ap.add_argument("--input", required=True, type=Path, help="склеенный ряд 1H (.parquet или .csv)")
    ap.add_argument("--symbol", help="тикер (по умолчанию — из имени файла)")
    ap.add_argument("--out", type=Path, help="куда сохранить; по умолчанию <SYM>_1hour_consolidations_v3.2.parquet рядом со входом")
    ap.add_argument("--keep-open", action="store_true", help="оставить консолидации без выхода (target = NaN)")
    a = ap.parse_args()
    symbol = a.symbol or a.input.stem.split("_")[0]
    t0 = time.time()
    df = read_bars(a.input)
    step = df["time"].diff().median()
    if step != pd.Timedelta(hours=1):
        print(f"внимание: шаг баров {step}, детектор и признаки настроены на 1H", file=sys.stderr)
    data, _ = build(df, symbol, keep_open=a.keep_open)
    out = a.out or a.input.with_name(f"{symbol}_1hour_consolidations_v3.2.parquet")
    out.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(out) if out.suffix == ".parquet" else data.to_csv(out, index=False)
    print(f"{symbol} 1H: {len(df):,} баров → {len(data)} консолидаций, Long {data.target.mean():.0%}; {time.time()-t0:.0f} с → {out}")


if __name__ == "__main__":
    main()
