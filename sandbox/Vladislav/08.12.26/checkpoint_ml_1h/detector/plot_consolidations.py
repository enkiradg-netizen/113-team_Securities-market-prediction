"""
Снимки консолидаций 1H для визуальной проверки детектора: N консолидаций (поровну Long и Short, равномерно по истории).

    python detector/plot_consolidations.py --symbol ES --n 10
    python detector/plot_consolidations.py --symbol GC --n 6 --from 2025-01-01 --to 2025-07-01

Берёт склеенный ряд datasets/continuous/<SYM>_1hour_continuous.parquet (его делает prepare_dataset.py),
прогоняет детектор и рисует PNG + PDF в datasets/snapshots/. Обозначения: ① ② ③ — точки, ◆ — касание середины,
пунктир — момент формирования (до него включительно модель видит данные), жёлтый — ЛП, фиолетовый — СЛП.
"""
import argparse, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
from consolidation_detector import DetectorParams, detect_zones, daily_trend
from consolidation_detector.detector import HIGH_KINDS

BLUE, RED, GREEN, AMBER, PURPLE = "#1240e0", "#c8343a", "#1f8a5b", "#d08a00", "#8e24aa"
plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .2})


def draw(ax, z, H, L, O, C, ny, num):
    p1, p2, p3, f, ex = int(z.p1_idx), int(z.p2_idx), int(z.p3_idx), int(z.formed_idx), int(z.exit_idx)
    tm = p3 + int(z.bars_to_mid); hi, lo = z.box_hi, z.box_lo; w = hi - lo; mid = (hi + lo) / 2; top = z.p1_kind in HIGH_KINDS
    a, b = max(p1 - 25, 0), min(ex + 12, len(C)); x = np.arange(a, b)
    ax.vlines(x, L[a:b], H[a:b], color="#7d879c", lw=.7)
    ax.bar(x, np.abs(C[a:b] - O[a:b]) + 1e-9, bottom=np.minimum(O[a:b], C[a:b]), width=.72, color=np.where(C[a:b] >= O[a:b], GREEN, RED), zorder=3)
    ax.add_patch(plt.Rectangle((p1 - .5, lo), ex - p1, w, fc=BLUE, alpha=.07, ec=BLUE, lw=1.4, zorder=2))
    ax.hlines(mid, p3, ex - .5, color=BLUE, lw=.9, ls=(0, (4, 3)), zorder=2)
    for i, price, lab in [(p1, hi if top else lo, "1"), (p2, lo if top else hi, "2"), (p3, hi if top else lo, "3")]:
        ax.plot(i, price, "o", ms=8, mfc="white", mec=BLUE, mew=1.6, zorder=6)
        ax.text(i, price, lab, ha="center", va="center", fontsize=7, fontweight="bold", color=BLUE, zorder=7)
    ax.plot(tm, mid, "D", ms=5, color=BLUE, zorder=6); ax.axvline(f, color=BLUE, lw=1, ls=":", zorder=1)
    for e in z.episodes:
        if e["start"] >= ex: continue
        s_, e_ = e["start"], min(e["end"], ex - 1); slp = e["closes"] > 0; col = PURPLE if slp else AMBER
        ext = (H[s_:e_ + 1].max() - hi) if e["side"] == "top" else (lo - L[s_:e_ + 1].min())
        y0 = hi if e["side"] == "top" else lo - ext
        ax.add_patch(plt.Rectangle((s_ - .45, y0), e_ - s_ + .9, ext, fc=col, alpha=.25, ec=col, lw=1, zorder=4))
        ax.text((s_ + e_) / 2, hi + ext * 1.05 if e["side"] == "top" else lo - ext * 1.05, "СЛП" if slp else "ЛП",
                ha="center", va="bottom" if e["side"] == "top" else "top", fontsize=6, color=col, fontweight="bold", zorder=7)
    up = z.label == 1; col = GREEN if up else RED
    ax.annotate("выход Long ▲" if up else "выход Short ▼", (ex, C[ex]), xytext=(8, 14 if up else -14), textcoords="offset points",
                color=col, fontweight="bold", fontsize=8, arrowprops=dict(arrowstyle="-", color=col, lw=1), zorder=8)
    ax.plot(ex, C[ex], "o", color=col, ms=4, zorder=8)
    t = np.linspace(a, b - 1, 4).astype(int); ax.set_xticks(t, [ny.iloc[i].strftime("%d.%m.%y %H:%M") for i in t])
    ax.set_title(f"#{num}  {ny.iloc[p1]:%d.%m.%Y %H:%M} → {ny.iloc[ex]:%d.%m %H:%M} · т.1 {z.p1_kind} · ширина {z.width_candles:.1f} св. · {ex-p1} баров",
                 fontsize=8.5, loc="left")



def main():
    ap = argparse.ArgumentParser(description="Снимки консолидаций 1H")
    ap.add_argument("--symbol", required=True); ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--from", dest="a"); ap.add_argument("--to", dest="b")
    ap.add_argument("--data", type=Path, default=HERE.parent / "datasets")
    a = ap.parse_args()
    df = pd.read_parquet(a.data / "continuous" / f"{a.symbol}_1hour_continuous.parquet").drop_duplicates("time").reset_index(drop=True)
    zones, _ = detect_zones(df, DetectorParams(), daily_trend(df))
    zones = zones[zones.label > 0].reset_index(drop=True)
    ny = pd.to_datetime(df.time, utc=True).dt.tz_convert("America/New_York")
    p1t = ny.iloc[zones.p1_idx.to_numpy()].reset_index(drop=True)
    ok = np.ones(len(zones), bool)
    if a.a: ok &= (p1t >= pd.Timestamp(a.a, tz="America/New_York")).to_numpy()
    if a.b: ok &= (p1t < pd.Timestamp(a.b, tz="America/New_York")).to_numpy()
    pick = []
    for lab, k in ((1, (a.n + 1) // 2), (2, a.n // 2)):
        idx = np.flatnonzero(ok & (zones.label == lab).to_numpy())
        if len(idx): pick += list(idx[np.linspace(0, len(idx) - 1, k + 2).astype(int)[1:-1]])
    pick = sorted(set(pick))
    H, L, O, C = (df[c].to_numpy(float) for c in ["high", "low", "open", "close"])
    rows = int(np.ceil(len(pick) / 2))
    fig, axes = plt.subplots(rows, 2, figsize=(16.5, 4.2 * rows), squeeze=False)
    for k, ax in enumerate(axes.ravel(), 1):
        if k > len(pick): ax.axis("off"); continue
        draw(ax, zones.iloc[pick[k - 1]], H, L, O, C, ny, k)
    fig.suptitle(f"{a.symbol} 1H · {len(pick)} консолидаций детектора v3.2 · ① ② ③ — точки, ◆ — касание середины, "
                 f"┆ — момент формирования, жёлтый — ЛП, фиолетовый — СЛП", x=.01, ha="left", fontsize=11)
    plt.tight_layout(rect=[0, 0, 1, .98])
    out = a.data / "snapshots"; out.mkdir(parents=True, exist_ok=True)
    name = f"{a.symbol}_1hour_{len(pick)}_consolidations"
    fig.savefig(out / f"{name}.png", dpi=95); fig.savefig(out / f"{name}.pdf"); plt.close(fig)
    print("сохранено:", out / f"{name}.png")


if __name__ == "__main__":
    main()
