"""Признаки консолидации на заданный бар t (по умолчанию — момент формирования). Используются только бары до t включительно."""
import numpy as np
import pandas as pd

from .detector import HIGH_KINDS
from .trend import daily_bars


class Bars:
    """Массивы рабочего ТФ для расчёта признаков. Нужны open/high/low/close/volume; transactions, atr_30, atr_30_pct,
    std_30_pct — если есть (иначе ATR/STD считаются по дневным барам из этого же файла, transactions = NaN)."""

    def __init__(self, df: pd.DataFrame, trend: np.ndarray):
        self.O, self.H, self.L, self.C, self.V = (df[c].to_numpy(dtype=float) for c in ["open", "high", "low", "close", "volume"])
        self.TX = df["transactions"].to_numpy(dtype=float) if "transactions" in df else np.full(len(df), np.nan)
        if {"atr_30", "atr_30_pct", "std_30_pct"} <= set(df.columns):
            self.ATR = df["atr_30"].ffill().bfill().to_numpy()
            self.ATRP, self.STDP = df["atr_30_pct"].ffill().bfill().to_numpy(), df["std_30_pct"].ffill().bfill().to_numpy()
        else:
            d, sid = daily_bars(df)
            pc = d["close"].shift(1)
            tr = np.maximum(d["high"], pc.fillna(d["high"])) - np.minimum(d["low"], pc.fillna(d["low"]))
            atr = tr.rolling(30, min_periods=5).mean().shift(1).bfill()
            std = (d["close"].pct_change() * 100).rolling(30, min_periods=5).std().shift(1).bfill()
            self.ATR = atr.to_numpy()[sid]; self.ATRP = (atr / pc.bfill() * 100).to_numpy()[sid]; self.STDP = std.to_numpy()[sid]
        self.trend = trend

    def profile(self, a, t, lo, hi, nb=20):
        """Профиль объёма между lo и hi по барам a..t: объём бара делится поровну между уровнями, которые он прошёл."""
        edges = np.linspace(lo, hi, nb + 1); prof = np.zeros(nb)
        for i in range(a, t + 1):
            l, h = max(self.L[i], lo), min(self.H[i], hi)
            if h <= l:
                continue
            k0 = max(np.searchsorted(edges, l, "right") - 1, 0)
            k1 = min(max(np.searchsorted(edges, h, "left"), k0 + 1), nb)
            prof[k0:k1] += self.V[i] / (k1 - k0)
        return prof


def zone_features(b: Bars, z, t: int) -> dict:
    """z — строка таблицы зон детектора (namedtuple), t — бар, на который считаются признаки."""
    H, L, O, C, V, TX = b.H, b.L, b.O, b.C, b.V, b.TX
    a, i2, i3 = int(z.p1_idx), int(z.p2_idx), int(z.p3_idx)
    hi, lo = z.box_hi, z.box_lo; w = hi - lo; top = z.p1_kind in HIGH_KINDS
    f = dict(level_top=int(top), level_tona=int(z.p1_kind.startswith("ТОна")),
             width_candles=z.width_candles, width_pct=100 * w / lo, width_atr=w / b.ATR[t],
             dur_bars=t - a, bars_p1_p3=i3 - a, bars_to_mid=z.bars_to_mid, steps_12=z.steps_12,
             pre_mid_shadow_w=z.pre_mid_shadow_w, pre_mid_close_w=z.pre_mid_close_w)
    # ложные пробои (ЛП — без закрытий снаружи, СЛП — с закрытиями) у верхней (ceil) и нижней (bottom) границы
    for side in ("top", "bot"):
        eps = [e for e in z.episodes if e["side"] == side and e["start"] <= t]
        pre = "ceil" if side == "top" else "bottom"
        f[pre + "_lp"] = sum(e["closes"] == 0 for e in eps); f[pre + "_slp"] = sum(e["closes"] > 0 for e in eps)
        seg = slice(i2 + 1, t + 1)
        f[pre + "_max_shadow_w"] = max(0, (H[seg].max() - hi) / w if side == "top" else (lo - L[seg].min()) / w)
        f[pre + "_max_close_w"] = max(0, (C[seg].max() - hi) / w if side == "top" else (lo - C[seg].min()) / w)
    # положение цены и контекст
    f["close_pos"] = (C[t] - lo) / w                                        # 0 — нижняя граница, 1 — верхняя
    f["dist_from_level"] = 1 - f["close_pos"] if top else f["close_pos"]   # 0 — у уровня точки 1/3, 1 — у другой границы
    f["move_since_p1_w"] = (C[t] - C[a]) / w
    f["trend_d1"] = int(b.trend[t])
    f["move_before_p1_w"] = (C[a] - C[max(a - 48, 0)]) / w          # 48 баров = 2 торговых дня на 1H
    f["atr_pct"], f["std_pct"] = b.ATRP[t], b.STDP[t]
    # профиль объёма от точки 1
    prof = b.profile(a, t, lo, hi); s = prof.sum()
    f["poc_pos"] = (np.argmax(prof) + 0.5) / len(prof) if s > 0 else 0.5
    f["poc_zone"] = -1 if f["poc_pos"] < 1 / 3 else (1 if f["poc_pos"] > 2 / 3 else 0)
    f["vol_upper_share"] = prof[len(prof) // 2:].sum() / s if s > 0 else 0.5
    f["vol_top_third"] = prof[2 * len(prof) // 3:].sum() / s if s > 0 else 1 / 3
    f["vol_bottom_third"] = prof[:len(prof) // 3].sum() / s if s > 0 else 1 / 3
    vv = V[a:t + 1]; n3 = max(len(vv) // 3, 1)
    f["vol_rel"] = vv.mean() / max(V[max(a - 200, 0):a].mean(), 1)   # 200 баров ≈ 8–9 торговых дней на 1H
    f["vol_trend"] = vv[-n3:].mean() / max(vv[:n3].mean(), 1)
    # дельта — ОЦЕНКА: объём × знак бара (реальной стороны сделки в барах нет)
    d = np.sign(C[a:t + 1] - O[a:t + 1]) * vv
    f["delta_share"] = d.sum() / max(vv.sum(), 1)
    up = C[a:t + 1] > (hi + lo) / 2
    f["delta_upper"] = d[up].sum() / max(vv.sum(), 1); f["delta_lower"] = d[~up].sum() / max(vv.sum(), 1)
    f["delta_price_div"] = f["delta_share"] - np.clip(f["move_since_p1_w"], -1, 1) * 0.5
    # сделки (transactions)
    tx = TX[a:t + 1]; size = vv / np.maximum(tx, 1)
    f["trade_size_trend"] = size[-n3:].mean() / max(size[:n3].mean(), 1e-9)
    f["tx_trend"] = tx[-n3:].mean() / max(tx[:n3].mean(), 1)
    f["tx_price_div"] = np.sign(C[t] - C[a]) * (1 - f["tx_trend"])
    return f
