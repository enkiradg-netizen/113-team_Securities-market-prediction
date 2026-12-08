"""
Подготовка датасета консолидаций 1H из папки с контрактами фьючерса.

Что делает (для каждого фьючерса):
  1. Читает часовые бары всех контрактов из папки (по одному файлу на контракт: ESH2.csv, ESM2.csv, ...).
  2. Склеивает контракты в один непрерывный ряд — так же, как continuous-фьючерсы TradingView (ES1!):
     переход на следующий контракт, когда его дневной объём больше, чем у текущего (у нас — 2 дня подряд,
     чтобы разовый всплеск не давал ложный переход; если текущий перестал торговаться — переход сразу).
     Разрыв цены на переходе убирается back-adjust: вся история ДО перехода умножается на
     close нового / close старого на последнем часовом баре, где торговались оба (ratio back-adjust).
  3. Запускает детектор консолидаций v3.2 и считает 40 признаков на момент формирования каждой консолидации.
  4. Сохраняет:
       <out>/<SYM>_1hour_consolidations_v3.2.parquet   — датасет (одна строка = одна консолидация с выходом);
                                                         по умолчанию <out> = checkpoint_ml_1h/datasets
       <out>/continuous/<SYM>_1hour_continuous.parquet  — склеенный ряд 1H
       <out>/continuous/<SYM>_rolls.csv                 — переходы между контрактами и коэффициенты

Запуск из папки checkpoint_ml_1h (<бары_1H> — папка с часовыми барами по контрактам; в репозитории команды это
data/raw/futures/bars/1hour, данные — с общего диска):
    # один фьючерс: папка с файлами контрактов
    python detector/prepare_dataset.py --input <бары_1H>/ES
    # сразу все: папка, внутри которой по подпапке на фьючерс (ES/, GC/, ...)
    python detector/prepare_dataset.py --input <бары_1H>

Формат файла контракта (.csv или .parquet, как отдаёт Massive): ticker, window_start (нс, UTC) или time,
session_end_date (торговая дата), open, high, low, close, volume, transactions.
Подробно — docs/03_data_preparation.md.
"""
import argparse, re, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from consolidation_detector.build_dataset import build          # noqa: E402

DEFAULT_OUT = HERE.parent / "datasets"
MONTHS = "FGHJKMNQUVXZ"
CONFIRM_DAYS = 2                      # сколько дней подряд следующий контракт должен обгонять текущий по объёму
# Торгуемые месяцы всех фьючерсов проекта (как в config/instruments.yaml репозитория команды).
# Для фьючерса не из списка — --roll-months, иначе в цепочку попадут все контракты из папки.
ROLL_MONTHS = {
    **dict.fromkeys(["ES", "NQ", "YM", "RTY", "NKD", "PA", "6J", "6B", "6A", "6S", "ZN", "ZF", "ZT", "ZB", "TN", "UB", "Z3N"], "HMUZ"),
    **dict.fromkeys(["CL", "NG", "BZ", "RB", "HO"], "FGHJKMNQUVXZ"),
    "GC": "GJMQZ", "HG": "HKNUZ", "SI": "HKNUZ", "PL": "FJNV",
    "ZC": "HKNZ", "ZS": "FHKNX", "ZW": "HKNUZ", "ZM": "FHKNZ", "ZL": "FHKNZ", "LE": "GJMQVZ", "HE": "GJMNQVZ", "GF": "FHJKQUVX",
}
PRICES = ["open", "high", "low", "close"]


def contract_expiry(ticker: str, root: str, first_day: str) -> tuple[int, int]:
    """(год, месяц) поставки из тикера: ESH2 → (2022, 3), NKDH27 → (2027, 3). Однозначный год — ближайший к началу торгов."""
    m = re.fullmatch(rf"{re.escape(root)}([{MONTHS}])(\d{{1,2}})", ticker)
    if not m:
        raise ValueError(f"не понимаю тикер {ticker} (ожидается {root}<месяц><год>, например {root}H2)")
    month, y = MONTHS.index(m.group(1)) + 1, m.group(2)
    if len(y) == 2:
        return 2000 + int(y), month
    first_year = int(first_day[:4]); year = first_year // 10 * 10 + int(y)
    if year < first_year - 1:
        year += 10
    return year, month


def load_contracts(folder: Path, root: str) -> dict:
    files = sorted(list(folder.glob("*.csv")) + list(folder.glob("*.parquet")))
    out = {}
    for f in files:
        if f.stat().st_size < 10:          # пустой файл: контракт ещё не торговался (например, дальний NKDH27)
            continue
        d = pd.read_parquet(f) if f.suffix == ".parquet" else pd.read_csv(f)
        if d.empty:
            continue
        d["time"] = pd.to_datetime(d["window_start"], unit="ns", utc=True) if "window_start" in d else pd.to_datetime(d["time"], utc=True)
        d["session_end_date"] = d["session_end_date"].astype(str)
        if "transactions" not in d:
            d["transactions"] = np.nan
        out[f.stem] = d.sort_values(["time", "session_end_date"]).reset_index(drop=True)
    if not out:
        raise SystemExit(f"в {folder} нет файлов контрактов (.csv / .parquet)")
    return out


def make_plan(bars: dict, chain: list) -> pd.DataFrame:
    """Какой контракт текущий в каждый торговый день. Переход — когда следующий обгоняет текущий по дневному объёму
    CONFIRM_DAYS дней подряд или текущий закончил торговаться. Назад не возвращаемся, через контракт не прыгаем."""
    vol = {c: bars[c].groupby("session_end_date")["volume"].sum().to_dict() for c in chain}
    days = sorted(set().union(*[v.keys() for v in vol.values()]))
    last_day = {c: max(vol[c]) for c in chain}
    v = lambda c, d: vol[c].get(d, 0) if c is not None else 0
    nxt = lambda k: chain[k + 1] if k + 1 < len(chain) else None      # у последнего контракта в папке следующего нет
    i = max(range(len(chain)), key=lambda k: v(chain[k], days[0]))
    plan, ahead = [], 0
    for day in days:
        fv, nv = v(chain[i], day), v(nxt(i), day)
        finished = day > last_day[chain[i]]
        if fv > 0 or finished or (ahead > 0 and nv > 0):
            ahead = ahead + 1 if nv > fv else 0
        if nxt(i) is not None and (ahead >= CONFIRM_DAYS or (finished and nv > 0)):
            i += 1; ahead = 0
        plan.append(dict(date=day, front=chain[i], front_volume=v(chain[i], day), next=nxt(i), next_volume=v(nxt(i), day)))
    return pd.DataFrame(plan)


def stitch(bars: dict, plan: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Склейка ratio back-adjust. Возвращает (ряд, таблица переходов)."""
    rolls = []
    prev = plan["front"].shift()
    for _, r in plan[plan["front"] != prev].iloc[1:].iterrows():
        old, new, day = prev[r.name], r["front"], r["date"]
        key = ["time", "session_end_date"]
        before = lambda b: b[b["session_end_date"] < day].set_index(key)["close"]
        both = pd.concat([before(bars[old]), before(bars[new])], axis=1, keys=["old", "new"]).dropna()
        ratio = float(both.iloc[-1]["new"] / both.iloc[-1]["old"]) if len(both) else 1.0
        rolls.append(dict(date=day, from_contract=old, to_contract=new, ratio=round(ratio, 6),
                          gap_pct=round((ratio - 1) * 100, 3), common_bar=str(both.index[-1][0]) if len(both) else ""))
    rolls = pd.DataFrame(rolls)
    pieces = [bars[f][bars[f]["session_end_date"] == d] for d, f in zip(plan["date"], plan["front"])]
    s = pd.concat(pieces, ignore_index=True).rename(columns={"ticker": "contract", "session_end_date": "trade_date"})
    s["factor"] = 1.0
    for r in rolls.itertuples():
        s.loc[s["trade_date"] < r.date, "factor"] *= r.ratio
    for c in PRICES:
        s[c] = s[c] * s["factor"]
    cols = ["time", "trade_date", "contract", *PRICES, "volume", "transactions", "factor"]
    return s[cols].sort_values("time").reset_index(drop=True), rolls


def prepare(folder: Path, out: Path, symbol: str | None = None, roll_months: str | None = None) -> pd.DataFrame:
    t0 = time.time()
    root = symbol or folder.name
    bars = load_contracts(folder, root)
    months = roll_months or ROLL_MONTHS.get(root)
    exp = {c: contract_expiry(c, root, bars[c]["session_end_date"].iloc[0]) for c in bars}
    chain = sorted([c for c in bars if months is None or MONTHS[exp[c][1] - 1] in months], key=lambda c: exp[c])
    plan = make_plan(bars, chain)
    series, rolls = stitch(bars, plan)
    (out / "continuous").mkdir(parents=True, exist_ok=True)
    series.to_parquet(out / "continuous" / f"{root}_1hour_continuous.parquet", index=False)
    rolls.to_csv(out / "continuous" / f"{root}_rolls.csv", index=False)
    df = series.drop_duplicates("time").reset_index(drop=True)     # бар на стыке сессий бывает разбит на два с одним time
    data, _ = build(df, root)
    data.to_parquet(out / f"{root}_1hour_consolidations_v3.2.parquet", index=False)
    print(f"{root}: {len(chain)} контрактов, {len(rolls)} переходов, {len(df):,} баров 1H "
          f"{df.time.iloc[0]:%d.%m.%Y}–{df.time.iloc[-1]:%d.%m.%Y} → {len(data)} консолидаций "
          f"(Long {data.target.mean():.0%}); {time.time() - t0:.0f} с", flush=True)
    return data


def main():
    ap = argparse.ArgumentParser(description="Склейка контрактов 1H + датасет консолидаций (детектор v3.2)")
    ap.add_argument("--input", required=True, type=Path, help="папка с контрактами одного фьючерса или папка с подпапками фьючерсов")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"куда сохранять (по умолчанию {DEFAULT_OUT})")
    ap.add_argument("--symbol", help="код фьючерса, если папка названа иначе")
    ap.add_argument("--roll-months", help="торгуемые месяцы для склейки, например HMUZ")
    a = ap.parse_args()
    subdirs = sorted(p for p in a.input.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
    folders = subdirs if subdirs and not any(a.input.glob("*.csv")) and not any(a.input.glob("*.parquet")) else [a.input]
    for f in folders:
        prepare(f, a.out, a.symbol if len(folders) == 1 else None, a.roll_months if len(folders) == 1 else None)


if __name__ == "__main__":
    main()
