"""Тренд D1 для рабочего ТФ: направление структуры (та же логика излома, что в детекторе) по дневным барам,
собранным из рабочего файла по торговой дате. Бару рабочего ТФ доступен тренд только по уже закрытым дням."""
import numpy as np
import pandas as pd

from .swings import zigzag
from .detector import key_levels


def daily_bars(df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Дневные OHLC по колонке trade_date (если её нет — по дате Нью-Йорка) и номер дня для каждой строки."""
    key = df["trade_date"] if "trade_date" in df else df["time"].dt.tz_convert("America/New_York").dt.date
    sid, uniq = pd.factorize(key, sort=True)
    g = df.groupby(sid)
    d = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last()})
    return d.reset_index(drop=True), sid


def daily_trend(df: pd.DataFrame, k: float = 2.0, retr: float = 0.30, time_retr: float = 0.30, lookback: int = 20) -> np.ndarray:
    """+1 / -1 / 0 для каждого бара рабочего ТФ: направление дневной структуры на конец предыдущего дня."""
    d, sid = daily_bars(df)
    lh, ll = np.log(d["high"].to_numpy()), np.log(d["low"].to_numpy())
    pc = d["close"].shift(1)
    ltr = np.log(np.maximum(d["high"], pc.fillna(d["high"])) / np.minimum(d["low"], pc.fillna(d["low"])))
    sv = ltr.rolling(lookback, min_periods=5).median().shift(1).bfill().to_numpy()
    track = []
    key_levels([dict(s) for s in zigzag(lh, ll, k * sv)], retr, time_retr, 1, track=track)
    dir_day = np.zeros(len(d), dtype=int)
    for confirm, direction in track:
        dir_day[confirm:] = direction
    prev_day = np.concatenate([[0], dir_day[:-1]])          # на день s известен тренд по закрытию дня s-1
    return prev_day[sid]
