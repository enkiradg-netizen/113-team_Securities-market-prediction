"""«Обычная свеча»: типичный размер бара этого часа — единица измерения ширины, ног и теней."""
import numpy as np
import pandas as pd


def log_true_range(df: pd.DataFrame) -> pd.Series:
    """True range в логарифмах: ln(max(H, C_prev) / min(L, C_prev))."""
    prev_close = df["close"].shift(1)
    hi = np.maximum(df["high"], prev_close.fillna(df["high"]))
    lo = np.minimum(df["low"], prev_close.fillna(df["low"]))
    return np.log(hi / lo)


def seasonal_scale(df: pd.DataFrame, ltr: pd.Series, lookback: int, tz: str) -> pd.Series:
    """Медиана log true range за прошлые lookback баров того же часа (без заглядывания вперёд)."""
    hour = df["time"].dt.tz_convert(tz).dt.hour
    return ltr.groupby(hour).transform(
        lambda x: x.rolling(lookback, min_periods=max(5, lookback // 2)).median().shift(1))
