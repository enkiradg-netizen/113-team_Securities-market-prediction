"""Причинный ZigZag: свинги становятся известны только после разворота на заданную величину."""
import numpy as np


def zigzag(hi: np.ndarray, lo: np.ndarray, thr: np.ndarray) -> list[dict]:
    """Свинг: kind 'H'/'L', idx экстремума, price, confirm — бар, на котором свинг стал известен. Цены — логарифмы."""
    n = len(hi)
    swings = []
    mode = 0                     # 0 — не определено, 1 — ищем хай, -1 — ищем лоу
    hmax, hidx, lmin, lidx = hi[0], 0, lo[0], 0
    for t in range(1, n):
        if mode == 0:
            if hi[t] > hmax:
                hmax, hidx = hi[t], t
            if lo[t] < lmin:
                lmin, lidx = lo[t], t
            if hmax - lo[t] >= thr[t] and hidx < t:
                swings.append(dict(kind="H", idx=hidx, price=hmax, confirm=t))
                mode, lmin, lidx = -1, lo[t], t
            elif hi[t] - lmin >= thr[t] and lidx < t:
                swings.append(dict(kind="L", idx=lidx, price=lmin, confirm=t))
                mode, hmax, hidx = 1, hi[t], t
            continue
        if mode == 1:
            if hi[t] > hmax:
                hmax, hidx = hi[t], t
            elif hmax - lo[t] >= thr[t]:
                swings.append(dict(kind="H", idx=hidx, price=hmax, confirm=t))
                mode = -1
                j = hidx + 1 + int(np.argmin(lo[hidx + 1:t + 1]))
                lmin, lidx = lo[j], j
        else:
            if lo[t] < lmin:
                lmin, lidx = lo[t], t
            elif hi[t] - lmin >= thr[t]:
                swings.append(dict(kind="L", idx=lidx, price=lmin, confirm=t))
                mode = 1
                j = lidx + 1 + int(np.argmax(hi[lidx + 1:t + 1]))
                hmax, hidx = hi[j], j
    return swings
