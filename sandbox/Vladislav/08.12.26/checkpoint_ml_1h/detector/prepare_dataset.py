"""
Подготовка датасета консолидаций 1H из сырых баров фьючерса.

Сырые данные кладутся в папку checkpoint_ml_1h/raw_data_here/ (подробно — raw_data_here/README.md) в одном из видов:
  А) НЕ склеенные: подпапка на фьючерс, внутри по файлу на контракт —  raw_data_here/ES/ESH2.csv, ESM2.csv, ...
  Б) УЖЕ склеенные: один файл на фьючерс —                             raw_data_here/ES_1hour.csv (или .parquet)
Бары 1H; более мелкие (например, 15 минут) сами собираются в 1H.

Что делает скрипт (для каждого фьючерса):
  1. Вид А — склеивает контракты в один непрерывный ряд, как continuous-фьючерсы TradingView (ES1!):
     переход на следующий контракт, когда его дневной объём больше, чем у текущего (у нас — 2 дня подряд,
     чтобы разовый всплеск не давал ложный переход; если текущий перестал торговаться — переход сразу).
     Разрыв цены на переходе убирается back-adjust: вся история ДО перехода умножается на
     close нового / close старого на последнем часовом баре, где торговались оба (ratio back-adjust).
     Вид Б — ряд берётся как есть.
  2. Запускает детектор консолидаций v3.2 и считает 40 признаков на момент формирования каждой консолидации.
  3. Сохраняет в checkpoint_ml_1h/datasets/:
       <SYM>_1hour_consolidations_v3.2.parquet       — датасет (одна строка = одна консолидация с выходом)
       continuous/<SYM>_1hour_continuous.parquet     — склеенный ряд 1H
       continuous/<SYM>_rolls.csv                    — переходы между контрактами (только для вида А)
       <name>_1hour_consolidations_v3.2.parquet      — с --name: датасет участника, все его фьючерсы в одном файле

Запуск из папки checkpoint_ml_1h:
    python detector/prepare_dataset.py --name iura           # всё из raw_data_here/ + датасет участника iura_1hour_...
    python detector/prepare_dataset.py                       # всё, что лежит в raw_data_here/
    python detector/prepare_dataset.py --input raw_data_here/ES          # один фьючерс
    python detector/prepare_dataset.py --input путь/к/другой/папке        # данные из другого места

Формат файла контракта (вид А, как отдаёт Massive): ticker, window_start (нс, UTC) или time, session_end_date
(торговая дата), open, high, low, close, volume, transactions. Формат склеенного ряда (вид Б): time, open, high, low,
close, volume; желательно transactions и trade_date. Подробно — docs/03_data_preparation.md.
"""
import argparse, re, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from consolidation_detector.build_dataset import build          # noqa: E402
from merge_datasets import combine                              # noqa: E402

DEFAULT_IN = HERE.parent / "raw_data_here"
DEFAULT_OUT = HERE.parent / "datasets"
CONTRACT_RE = re.compile(r"^[A-Z0-9]{1,4}[FGHJKMNQUVXZ]\d{1,2}$")   # имя файла контракта: ESH2, NKDH27, 6JM4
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


def to_1h(df: pd.DataFrame) -> pd.DataFrame:
    """Бары мельче часа собираются в 1H; часовые остаются как есть; крупнее — ошибка."""
    step = df["time"].sort_values().diff().median()
    if step > pd.Timedelta(hours=1):
        raise SystemExit(f"шаг баров {step}: нужны бары 1H или мельче (15 минут и т.п.)")
    if step == pd.Timedelta(hours=1):
        return df
    g = df.sort_values("time").groupby(df["time"].dt.floor("1h"))
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "transactions": "sum"}
    agg.update({c: "last" for c in ["trade_date", "contract", "factor"] if c in df})
    out = g.agg(agg).reset_index().rename(columns={"time": "time"})
    print(f"  бары по {int(step.total_seconds() // 60)} мин собраны в 1H: {len(df):,} → {len(out):,}")
    return out


def finish(df: pd.DataFrame, root: str, out: Path, t0: float, note: str) -> pd.DataFrame:
    """Сохраняет склеенный ряд 1H, строит датасет консолидаций, печатает сводку."""
    df = to_1h(df)
    (out / "continuous").mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "continuous" / f"{root}_1hour_continuous.parquet", index=False)
    df = df.drop_duplicates("time").reset_index(drop=True)     # бар на стыке сессий бывает разбит на два с одним time
    data, _ = build(df, root)
    data.to_parquet(out / f"{root}_1hour_consolidations_v3.2.parquet", index=False)
    print(f"{root}: {note}, {len(df):,} баров 1H {df.time.iloc[0]:%d.%m.%Y}–{df.time.iloc[-1]:%d.%m.%Y} → "
          f"{len(data)} консолидаций (Long {data.target.mean():.0%}); {time.time() - t0:.0f} с", flush=True)
    return data


def prepare(folder: Path, out: Path, symbol: str | None = None, roll_months: str | None = None) -> pd.DataFrame:
    """Вид А: папка с контрактами одного фьючерса → склейка → датасет."""
    t0 = time.time()
    root = symbol or folder.name
    bars = load_contracts(folder, root)
    months = roll_months or ROLL_MONTHS.get(root)
    exp = {c: contract_expiry(c, root, bars[c]["session_end_date"].iloc[0]) for c in bars}
    chain = sorted([c for c in bars if months is None or MONTHS[exp[c][1] - 1] in months], key=lambda c: exp[c])
    plan = make_plan(bars, chain)
    series, rolls = stitch(bars, plan)
    (out / "continuous").mkdir(parents=True, exist_ok=True)
    rolls.to_csv(out / "continuous" / f"{root}_rolls.csv", index=False)
    return finish(series, root, out, t0, f"склеено {len(chain)} контрактов, {len(rolls)} переходов")


def read_stitched(path: Path) -> pd.DataFrame:
    """Вид Б: уже склеенный ряд. Понимает разные названия колонок и время в секундах/мс/нс или строкой (UTC)."""
    d = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    d.columns = [str(c).strip().lower() for c in d.columns]
    d = d.rename(columns={k: "time" for k in ["datetime", "date", "timestamp", "window_start", "time_utc"] if k in d and "time" not in d})
    d = d.rename(columns={"vol": "volume", "session_end_date": "trade_date", "ticker": "contract"})
    need = {"time", "open", "high", "low", "close", "volume"}
    if not need <= set(d.columns):
        raise SystemExit(f"{path.name}: нет колонок {sorted(need - set(d.columns))} (нужны time, open, high, low, close, volume)")
    t = d["time"]
    if pd.api.types.is_numeric_dtype(t):
        unit = "ns" if t.max() > 1e17 else "us" if t.max() > 1e14 else "ms" if t.max() > 1e11 else "s"
        d["time"] = pd.to_datetime(t, unit=unit, utc=True)
    else:
        d["time"] = pd.to_datetime(t, utc=True)
    if "transactions" not in d:
        d["transactions"] = np.nan
    if "trade_date" in d:
        d["trade_date"] = d["trade_date"].astype(str)
    d["factor"] = d["factor"] if "factor" in d else 1.0
    d["contract"] = d["contract"] if "contract" in d else ""
    cols = ["time"] + [c for c in ["trade_date"] if c in d] + ["contract", *PRICES, "volume", "transactions", "factor"]
    return d[cols].sort_values("time").reset_index(drop=True)


def prepare_stitched(path: Path, out: Path, symbol: str | None = None) -> pd.DataFrame:
    t0 = time.time()
    root = symbol or path.stem.split("_")[0].upper()
    return finish(read_stitched(path), root, out, t0, "склеенный ряд из файла")


def is_data_file(p: Path) -> bool:
    return p.is_file() and p.suffix in (".csv", ".parquet") and p.stat().st_size > 10


def main():
    ap = argparse.ArgumentParser(description="Склейка контрактов 1H + датасет консолидаций (детектор v3.2)")
    ap.add_argument("--input", type=Path, default=DEFAULT_IN,
                    help=f"папка или файл с сырыми барами (по умолчанию {DEFAULT_IN.name}/)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"куда сохранять (по умолчанию {DEFAULT_OUT})")
    ap.add_argument("--symbol", help="код фьючерса, если имя папки/файла другое (только для одного фьючерса)")
    ap.add_argument("--roll-months", help="торгуемые месяцы для склейки фьючерса не из проекта, например HMUZ")
    ap.add_argument("--name", help="имя участника (vlad, enkira, sasha, iura): обработанные фьючерсы дополнительно "
                                   "собираются в его датасет <name>_1hour_consolidations_v3.2.parquet")
    a = ap.parse_args()
    src = a.input
    if src.is_file():
        jobs = [("stitched", src)]
    elif any(CONTRACT_RE.match(f.stem) for f in src.iterdir() if is_data_file(f)):
        jobs = [("contracts", src)]                                       # сама папка — контракты одного фьючерса
    else:
        jobs = [("contracts", p) for p in sorted(src.iterdir()) if p.is_dir() and not p.name.startswith((".", "_"))]
        jobs += [("stitched", f) for f in sorted(src.iterdir()) if is_data_file(f)]
    if not jobs:
        raise SystemExit(f"в {src} нет данных: положите туда подпапки с контрактами или склеенные файлы (см. raw_data_here/README.md)")
    one = len(jobs) == 1
    done = []
    for kind, p in jobs:
        if kind == "contracts":
            data = prepare(p, a.out, a.symbol if one else None, a.roll_months if one else None)
        else:
            data = prepare_stitched(p, a.out, a.symbol if one else None)
        done.append(data["symbol"].iloc[0] if len(data) else None)
    if a.name:
        combine(a.out, [s for s in done if s], a.name)       # датасет участника: только его фьючерсы


if __name__ == "__main__":
    main()
