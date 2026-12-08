"""
Детектор консолидаций по ключевым уровням, версия 3.2.

Точка 1 — ключевой уровень (ТОВД, ТОНД, ТОнаВД, ТОнаНД) независимо от тренда; точка 2 — противоположная
граница; точка 3 — возврат к уровню точки 1; затем цена доходит до середины диапазона — консолидация
сформирована. Выход — закрытие за границей дальше половины ширины. Рабочий ТФ — 1H.
Подробно — checkpoint_ml_1h/docs/01_detector.md.
"""
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd

from .scale import log_true_range, seasonal_scale
from .swings import zigzag

LAST_LOG = []                      # судьба каждого кандидата последнего прогона (для отладки)
HIGH_KINDS = ("ТОВД", "ТОнаНД")    # уровень сверху -> диапазон ниже
LOW_KINDS = ("ТОНД", "ТОнаВД")     # уровень снизу -> диапазон выше


@dataclass
class DetectorParams:
    k_scales: tuple = (2.0, 3.0, 4.0)
    retr: float = 0.30
    time_retr: float = 0.30
    shadow_kill: float = 1.5
    min_gap: int = 4
    p13_min: int = 8
    tol3: float = 0.15
    kill_frac: float = 0.25
    close_tol: float = 0.05
    exit_frac: float = 0.50
    max_out: int = 12
    max_wait: int = 150
    max_dur: int = 400
    min_w: float = 1.5           # ширина, обычных свечей
    max_w: float = 8.0
    tail_max: float = 0.85       # тень бара против движения больше стольких обычных свечей — ЛП, граница по соседнему бару
    bar_back: int = 5
    max_steps: int = 3           # обновлений экстремума от точки 1 к точке 2 (с паузой >= step_gap баров) — больше: лесенка по тренду
    step_gap: int = 3
    season_lookback: int = 20
    tz: str = "America/New_York"

    def to_dict(self):
        return asdict(self)


def key_levels(swings, retr, time_retr=0.30, min_gap=4, track=None):
    """Ключевые уровни по структуре свингов одного масштаба. Цены в логарифмах.

    Нога — от начала движения (start) до экстремума (ext). Встречный свинг — откат (pull).
    ТОВД/ТОНД: остановка, откат <= retr ноги. ТОнаВД/ТОнаНД: откат, после которого был новый экстремум.
    Излом (смена направления):
      а) откат глубже retr и продолжение в сторону отката — экстремум отката обновлён после
         промежуточного свинга (mid), например для нисходящего: хай, лоу выше дна, хай выше прежнего;
      б) откат за последний ТОнаВД/ТОнаНД (или за начало движения).
    """
    out = []
    d = 0; start = ext = pull = mid = last_tona = None
    prev_confirm = None
    for sw in swings:
        if track is not None and prev_confirm is not None:
            track.append((prev_confirm, d))     # направление структуры после обработки предыдущего свинга
        prev_confirm = sw["confirm"]
        if d == 0:
            if start is None:
                start = sw; continue
            d = 1 if sw["kind"] == "H" else -1
            ext = sw; continue
        up = d == 1
        with_kind = "H" if up else "L"
        beyond = (lambda a, b: a > b) if up else (lambda a, b: a < b)      # дальше по ходу движения
        if sw["kind"] == with_kind:
            if beyond(sw["price"], ext["price"]):
                if pull is not None:
                    if pull["idx"] - ext["idx"] >= min_gap and sw["idx"] - pull["idx"] >= min_gap:
                        out.append(dict(kind="ТОнаВД" if up else "ТОнаНД", idx=pull["idx"], price=pull["price"], known=sw["confirm"]))
                    last_tona = pull
                ext, pull, mid = sw, None, None
            elif pull is not None and (mid is None or beyond(sw["price"], mid["price"])):
                mid = sw          # промежуточный свинг внутри отката (ближайший к продолжению движения)
            continue
        # встречный свинг
        move = abs(ext["price"] - start["price"])
        if pull is not None and mid is not None and not beyond(sw["price"], pull["price"]) and sw["price"] != pull["price"]:
            depth_prev = abs(ext["price"] - pull["price"]) / move if move > 0 else 1.0
            leg_bars = max(1, ext["idx"] - start["idx"])
            if depth_prev > retr and (sw["idx"] - ext["idx"]) > time_retr * leg_bars:
                # излом (а): откат глубже retr и обновил свой экстремум после промежуточного свинга
                if mid["idx"] - pull["idx"] >= min_gap and sw["idx"] - mid["idx"] >= min_gap:
                    out.append(dict(kind="ТОнаНД" if up else "ТОнаВД", idx=mid["idx"], price=mid["price"], known=sw["confirm"]))
                d = -d; start = ext; ext = sw; pull = None; last_tona = mid; mid = None
                continue
        if pull is None or not beyond(sw["price"], pull["price"]):
            if pull is None or sw["price"] != pull["price"]:
                pull, mid = sw, None
        depth = abs(ext["price"] - pull["price"]) / move if move > 0 else 1.0
        slow = (pull["idx"] - ext["idx"]) > time_retr * max(1, ext["idx"] - start["idx"])
        if (depth <= retr or not slow) and not ext.get("_stop"):
            ext["_stop"] = True
            out.append(dict(kind="ТОВД" if up else "ТОНД", idx=ext["idx"], price=ext["price"], known=sw["confirm"]))
        ref = last_tona["price"] if last_tona is not None else start["price"]
        if (pull["price"] < ref) if up else (pull["price"] > ref):
            # излом (б): откат за последний ТОна* / начало движения
            d = -d; start = ext; ext = pull; pull = None; mid = None; last_tona = None
    if track is not None and prev_confirm is not None:
        track.append((prev_confirm, d))
    return out


def boundary(lo_, hi_, lo_o, lc_, sv, i, top, p, lo_bound=0):
    """Граница по фракталу i (логарифмы). Возвращает (цена, бар, вынос-ЛП)."""
    ext = hi_[i] if top else lo_[i]
    against = (lc_[i] < lo_o[i]) if top else (lc_[i] > lo_o[i])
    tail = (hi_[i] - max(lo_o[i], lc_[i])) if top else (min(lo_o[i], lc_[i]) - lo_[i])
    if not against or tail <= p.tail_max * sv[i]:
        return ext, i, 0.0
    for j in range(i - 1, max(i - 1 - p.bar_back, lo_bound - 1), -1):
        if abs(lc_[j] - lo_o[j]) < 1e-12:
            continue
        if top and lc_[j] > lo_o[j]:
            if hi_[j] < max(lo_o[i], lc_[i]):      # граница прошла бы сквозь тело фрактала (гэп) — остаёмся на фрактале
                return ext, i, 0.0
            b = min(hi_[j], ext); return b, j, ext - b
        if not top and lc_[j] < lo_o[j]:
            if lo_[j] > min(lo_o[i], lc_[i]):
                return ext, i, 0.0
            b = max(lo_[j], ext); return b, j, b - ext
    return ext, i, 0.0


def detect_zones(df, p: "DetectorParams | None" = None, senior_trend=None):
    p = p or DetectorParams()
    lh = np.log(df["high"].to_numpy()); ll = np.log(df["low"].to_numpy()); lc = np.log(df["close"].to_numpy()); lo_o = np.log(df["open"].to_numpy())
    n = len(lc)
    sv = seasonal_scale(df, log_true_range(df), p.season_lookback, p.tz).to_numpy()
    sv = np.where(np.isfinite(sv), sv, np.nanmedian(sv))

    levels = {}
    for k in p.k_scales:
        sws = [dict(s) for s in zigzag(lh, ll, k * sv)]
        for lv in key_levels(sws, p.retr, p.time_retr, p.min_gap):
            key = (lv["idx"], lv["kind"])
            if key not in levels or levels[key]["scale"] > k:
                levels[key] = dict(lv, scale=k)
    funnel = dict(levels=len(levels), p12_short=0, broken_p1=0, broken_shadow=0, too_narrow=0, too_wide=0, killed=0, timeout=0, exit_before_formed=0, formed=0, overlap=0, accepted=0)

    cands = []
    LAST_LOG.clear()
    for lv in sorted(levels.values(), key=lambda v: v["idx"]):
        i1 = lv["idx"]; top = lv["kind"] in HIGH_KINDS
        p1, _, lp1 = boundary(ll, lh, lo_o, lc, sv, i1, top, p)
        i2 = None; p2 = None; e2 = None; lp2 = 0.0; i3 = None; dead = None
        for t in range(i1 + 1, min(n, i1 + p.max_wait)):
            ext_t = ll[t] if top else lh[t]
            if i2 is None or ((ext_t < e2) if top else (ext_t > e2)):
                i2, e2 = t, ext_t
                p2, _, lp2 = boundary(ll, lh, lo_o, lc, sv, i2, not top, p, lo_bound=i1 + 1)
            w = abs(p1 - p2)
            p1x = p1 + lp1 if top else p1 - lp1      # пробой считается за тенью-ЛП точки 1, а не за границей
            if w > 0 and ((lc[t] > p1x + p.kill_frac * w) if top else (lc[t] < p1x - p.kill_frac * w)):
                dead = "killed"; break
            back = (lh[t] >= p1 - p.tol3 * w) if top else (ll[t] <= p1 + p.tol3 * w)
            if back and t - i2 >= p.min_gap and t - i1 >= p.p13_min and i2 > i1:
                i3 = t; break
        if i3 is None:
            funnel[dead or "timeout"] += 1; LAST_LOG.append(dict(lv, fate=dead or "timeout", i2=i2, i3=None)); continue
        run = None; last = -99; steps = 0
        for t in range(i1 + 1, i2 + 1):
            x = -ll[t] if top else lh[t]
            if run is None or x > run:
                if t - last >= p.step_gap:
                    steps += 1
                last, run = t, x
        if steps > p.max_steps:
            funnel["staircase"] = funnel.get("staircase", 0) + 1; LAST_LOG.append(dict(lv, fate="staircase", i2=i2, i3=i3)); continue
        hi, lo = (p1, p2) if top else (p2, p1)
        w = hi - lo
        mid = (hi + lo) / 2; mid_t = None; broken = None; pre_sh = 0.0; pre_cl = 0.0
        wc = w / np.median(sv[i1:i3 + 1])
        if wc < p.min_w:
            funnel["too_narrow"] += 1; LAST_LOG.append(dict(lv, fate="too_narrow", i2=i2, i3=i3)); continue
        if wc > p.max_w:
            funnel["too_wide"] += 1; LAST_LOG.append(dict(lv, fate="too_wide", i2=i2, i3=i3)); continue
        # сопровождение: эпизоды за границами, формирование, выход
        ep = None; eps = []; formed = None; exit_t = None; label = 0
        tol, exf = p.close_tol * w, p.exit_frac * w
        for t in range(i2 + 1, min(n, i3 + p.max_dur)):
            if t > i3 and mid_t is None:
                if (ll[t] <= mid) if top else (lh[t] >= mid):
                    mid_t = t
                else:   # ЛП/СЛП за уровнем точки 1 до прихода к середине — не слом, пишем глубину признаком
                    pre_sh = max(pre_sh, (lh[t] - hi) if top else (lo - ll[t]))
                    pre_cl = max(pre_cl, (lc[t] - hi) if top else (lo - lc[t]))
                    if pre_cl > p.kill_frac * w:   # СЛП глубже kill_frac до середины — уровень точки 1 пробит
                        broken = "broken_p1"; break
            if lc[t] > hi + exf:
                exit_t, label = t, 1; break
            if lc[t] < lo - exf:
                exit_t, label = t, 2; break
            if (lh[t] - hi > p.shadow_kill * w) or (lo - ll[t] > p.shadow_kill * w):
                broken = "broken_shadow"; break          # тень глубже shadow_kill без закрытия-выхода ломает формацию
            for side, out_w, out_c in (("top", lh[t] > hi, lc[t] > hi + tol), ("bot", ll[t] < lo, lc[t] < lo - tol)):
                if ep is not None and ep["side"] == side:
                    if out_w:
                        ep["n"] += 1; ep["closes"] += int(out_c)
                        ep["depth"] = max(ep["depth"], (lh[t] - hi) if side == "top" else (lo - ll[t]))
                        ep["cdepth"] = max(ep["cdepth"], (lc[t] - hi) if side == "top" else (lo - lc[t]))
                    else:
                        ep["end"] = t - 1; eps.append(ep); ep = None
                elif out_w and ep is None:
                    ep = dict(side=side, start=t, n=1, closes=int(out_c),
                              depth=(lh[t] - hi) if side == "top" else (lo - ll[t]),
                              cdepth=max(0.0, (lc[t] - hi) if side == "top" else (lo - lc[t])))
            if ep is not None and ep["n"] > p.max_out:
                exit_t, label = t, (1 if ep["side"] == "top" else 2); ep = None; break
            if formed is None and t >= i3 + p.min_gap and t >= lv["known"] and mid_t is not None:
                formed = t
        if broken:
            funnel[broken] += 1; LAST_LOG.append(dict(lv, fate=broken, i2=i2, i3=i3)); continue
        if formed is None:
            funnel["exit_before_formed"] += 1; LAST_LOG.append(dict(lv, fate="exit_before_formed", i2=i2, i3=i3, exit=exit_t)); continue
        LAST_LOG.append(dict(lv, fate="formed", i2=i2, i3=i3, formed=formed, exit=exit_t, label=label))
        if ep is not None:
            ep["end"] = (exit_t or n) - 1; eps.append(ep)
        cands.append(dict(kind=lv["kind"], scale=lv["scale"], p1=i1, p2=i2, p3=i3, formed=formed,
                          exit=exit_t if exit_t is not None else -1, label=label, hi=hi, lo=lo, w_candles=wc, eps=eps, steps_12=steps, lp_p1=lp1 > 0, lp_p2=lp2 > 0, bars_to_mid=mid_t - i3, pre_mid_shadow_w=max(pre_sh, 0) / w, pre_mid_close_w=max(pre_cl, 0) / w))
        funnel["formed"] += 1

    # одна зона на одно место: пересечения по времени и цене — берём сформированную раньше
    cands.sort(key=lambda c: (c["formed"], c["p1"]))
    acc = []
    for c in cands:
        c_end = c["exit"] if c["exit"] >= 0 else n
        clash = False
        for a in acc:
            a_end = a["exit"] if a["exit"] >= 0 else n
            if c["p1"] <= a_end and a["p1"] <= c_end:
                ov = min(c["hi"], a["hi"]) - max(c["lo"], a["lo"])
                if ov > 0.5 * min(c["hi"] - c["lo"], a["hi"] - a["lo"]):
                    clash = True; break
        if clash:
            funnel["overlap"] += 1; c["blocked_by"] = a["p1"]; continue
        acc.append(c)
    funnel["accepted"] = len(acc)

    t = df["time"]
    rows = []
    for c in acc:
        w = c["hi"] - c["lo"]
        f = {}
        for side in ("top", "bot"):
            e_s = [e for e in c["eps"] if e["side"] == side]
            lp = [e for e in e_s if e["closes"] == 0]; slp = [e for e in e_s if e["closes"] > 0]
            pre = "ceil" if side == "top" else "bottom"
            top_z = c["kind"] in HIGH_KINDS
            extra = int(c["lp_p1"] and ((side == "top") == top_z)) + int(c["lp_p2"] and ((side == "top") != top_z))
            f[pre + "_lp"] = len(lp) + extra; f[pre + "_slp"] = len(slp)
            f[pre + "_max_shadow_w"] = round(max([e["depth"] for e in e_s], default=0) / w, 3)
            f[pre + "_max_close_w"] = round(max([e["cdepth"] for e in e_s], default=0) / w, 3)
        end = c["exit"] if c["exit"] >= 0 else n - 1
        rows.append(dict(start_time=t.iloc[c["p1"]], formed_time=t.iloc[c["formed"]], exit_time=t.iloc[c["exit"]] if c["exit"] >= 0 else pd.NaT,
                         p1_kind=c["kind"], scale=c["scale"], p1_idx=c["p1"], p2_idx=c["p2"], p3_idx=c["p3"], formed_idx=c["formed"],
                         exit_idx=c["exit"], label=c["label"], box_hi=float(np.exp(c["hi"])), box_lo=float(np.exp(c["lo"])),
                         width_candles=round(float(c["w_candles"]), 2), duration=int(end - c["p1"]), bars_to_mid=int(c["bars_to_mid"]), steps_12=int(c["steps_12"]), pre_mid_shadow_w=round(c["pre_mid_shadow_w"], 3), pre_mid_close_w=round(c["pre_mid_close_w"], 3),
                         senior_trend=int(senior_trend[c["formed"]]) if senior_trend is not None else 0, **f,
                         episodes=[dict(side=e["side"], start=int(e["start"]), end=int(e["end"]), closes=int(e["closes"])) for e in c["eps"]]))
    z = pd.DataFrame(rows)
    return z, funnel
