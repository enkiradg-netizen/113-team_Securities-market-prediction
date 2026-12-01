"""
Прогоняет детектор консолидаций по инструментам участника (по умолчанию моим)
и сохраняет найденные зоны в data/consolidations/.

Детектор — мой отдельный проект consolidation-detector, исходный балл в нём
взят из tg12/cdf. Фьючерсы беру из склейки, акции — по adj-ценам и только
основную сессию.

Ряд целиком детектор считает долго и берёт много памяти (около 5 ГБ на фьючерс),
поэтому ряд режется на куски по 2000 свечей. Каждый кусок считается с запасом:
1200 свечей истории до него, чтобы детектор не начинал с нуля, и 300 после,
чтобы зона у конца куска успела закончиться. Из куска берутся только зоны,
которые начались в его собственной части. Соседние куски перекрываются,
и на стыке зоны должны совпасть. Скрипт это проверяет. Если что-то разошлось,
он считает этот инструмент заново с запасами вдвое больше, до трёх попыток.
Так было с акцией PM: длинный эпизод начался у самого начала куска, при
запасе 1200 стык разошёлся, при 2400 совпал.

К каждой зоне добавляется её исходное окно (столбцы seed_*): свечи, по которым
детектор её нашёл, и их min Low / max High. Зона в выгрузке детектора
начинается только с подтверждения, а окно до неё — тихий участок,
без него длину зоны не сравнить с другими детекторами.

Уже посчитанные инструменты пропускаются, после обрыва можно просто запустить
ещё раз. Часовые бары моих инструментов — около 4,5 часа на 7 процессах,
каждый процесс берёт до 1 ГБ памяти. Если памяти мало, уменьшите WORKERS.

Кроме общих настроек проекта нужно поставить детектор:
    pip install "consolidation-detector[parquet] @ git+https://github.com/iuriikrot/consolidation-detector@d5c175f" altair==6.3.0

Запуск из корня репозитория:
    python sandbox/Iurii/28.11.26/build_consolidations.py                # мои инструменты
    python sandbox/Iurii/28.11.26/build_consolidations.py --member vlad  # инструменты другого участника
"""

import argparse
import multiprocessing
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
from consolidation_detector import __version__, analyze, load_parquet
from consolidation_detector.ui.consolidations import consolidations_table

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from src.data.project_config import futures_to_process, load_instruments, stocks_to_process  # noqa: E402

MEMBER = "iura"  # чьи инструменты считать, если не указан --member
BAR = "1hour"
WORKERS = 7

PIECE = 2000   # своя часть куска
BEFORE = 1200  # история до куска: 600 на MO не хватило, берём с запасом
AFTER = 300    # запас после куска
FULL = 300     # с этой свечи куска длинное окно CDF уже заполнено
CHECK = 850    # на стыке сверяем зоны, начавшиеся за 850 свечей до начала куска
TRIES = 3      # если стыки разошлись, запасы удваиваются: до куска 1200, потом 2400, потом 4800

FUTURES_DIR = ROOT / "data/processed/futures_continuous"
STOCKS_DIR = ROOT / "data/processed/stocks"
OUT_DIR = ROOT / "data/consolidations"

SAME = ["start_time", "start_available_at", "end_time", "end_available_at", "detected_at",
        "frame_known_at", "ended_known_at", "completed", "censored", "censor_reason", "left_censored",
        "close_low", "close_high", "ohlc_low", "ohlc_high", "confirmed_closes",
        "seed_start_time", "seed_end_time", "seed_bars", "seed_low", "seed_high"]
# эти номера детектор считает внутри куска, для всего ряда они ничего не значат
PIECE_LOCAL = ["case_id", "episode_id", "phase_id", "source_start_idx", "source_end_idx"]


def source_path(market, ticker):
    folder = FUTURES_DIR if market == "futures" else STOCKS_DIR
    return folder / f"{ticker}_{BAR}.parquet"


def result_path(market, ticker):
    return OUT_DIR / market / f"{ticker}_{BAR}.parquet"


def load_futures(ticker):
    bars = load_parquet(source_path("futures", ticker), interval=BAR, merge_session_parts=True)
    bars["symbol"] = ticker
    return bars


def load_stock(ticker):
    df = pd.read_parquet(source_path("stocks", ticker))
    df = df[df["in_session"]]
    bars = pd.DataFrame({
        "time": df["time"],
        "open": df["adj_open"],
        "high": df["adj_high"],
        "low": df["adj_low"],
        "close": df["adj_close"],
    }).reset_index(drop=True)
    bars["available_at"] = bars["time"] + pd.Timedelta(BAR)
    bars["symbol"] = ticker
    bars["contract"] = ticker
    return bars


def load_bars(market, ticker):
    return load_futures(ticker) if market == "futures" else load_stock(ticker)


def cut_pieces(bars, scale):
    # scale — во сколько раз увеличены запасы: 1, 2 или 4
    pieces = []
    for start in range(0, len(bars), PIECE):
        end = start + PIECE
        pieces.append({
            "bars": bars.iloc[max(0, start - BEFORE * scale):min(len(bars), end + AFTER * scale)].reset_index(drop=True),
            "own_from": bars["time"].iloc[start],
            "own_to": bars["time"].iloc[end] if end < len(bars) else None,
            "check_from": bars["time"].iloc[start - CHECK] if start > 0 else None,
        })
    return pieces


def add_seed(zones, cases):
    seeds = []
    for case_id, first in zip(zones["case_id"], zones["source_start_idx"]):
        case = cases[case_id]
        state = case["states"][int(first)]
        seed = case["bars"][state["seed_start_idx"]:state["seed_end_idx"] + 1]
        seeds.append({
            "seed_start_time": seed[0]["time"],
            "seed_end_time": seed[-1]["time"],
            "seed_bars": len(seed),
            "seed_low": state["anchor_low"],
            "seed_high": state["anchor_high"],
        })
    columns = ["seed_start_time", "seed_end_time", "seed_bars", "seed_low", "seed_high"]
    return pd.concat([zones.reset_index(drop=True), pd.DataFrame(seeds, columns=columns)], axis=1)


def find_in_piece(market, piece):
    mode = "continuous" if market == "futures" else "raw"
    bars = piece["bars"]
    result = analyze(bars, as_of=bars["available_at"].max(), price_mode=mode)
    zones = consolidations_table(result.cases, result.metadata["as_of"], price_mode=mode)
    zones = add_seed(zones, {case["id"]: case for case in result.cases})
    start = pd.to_datetime(zones["start_time"], utc=True)
    own = start >= piece["own_from"]
    if piece["own_to"] is not None:
        own &= start < piece["own_to"]
    check = pd.Series(False, index=zones.index)
    if piece["check_from"] is not None:
        check = (start >= piece["check_from"]) & (start < piece["own_from"])
    return zones[own], zones[check]


def joint_problems(parts, pieces):
    problems = []
    for k in range(1, len(parts)):
        before = parts[k - 1][0]
        before = before[pd.to_datetime(before["start_time"], utc=True) >= pieces[k]["check_from"]]
        mine = parts[k][1]
        a = before[SAME].sort_values("start_time").reset_index(drop=True)
        b = mine[SAME].sort_values("start_time").reset_index(drop=True)
        if not a.equals(b):
            problems.append(f"стык {k}: зоны разошлись")
        # у поздних зон эпизода окно из его начала, оно должно попасть туда, где окно CDF уже заполнено
        full_from = pieces[k]["bars"]["time"].iloc[FULL]
        if (pd.to_datetime(parts[k][0]["seed_end_time"], utc=True) < full_from).any():
            problems.append(f"кусок {k}: исходное окно зоны слишком близко к началу куска")
    for k in range(len(parts) - 1):
        # зону обрезал конец куска; на смене контракта зона обрывается и в целом ряду, это не ошибка
        if (parts[k][0]["censor_reason"] == "active_right_edge").any():
            problems.append(f"кусок {k}: зона не успела закончиться")
    return problems


def save_instrument(market, ticker, parts, pieces):
    problems = joint_problems(parts, pieces)
    if problems:
        return "файл не записан — " + "; ".join(problems)
    zones = pd.concat([own for own, _ in parts], ignore_index=True).drop(columns=PIECE_LOCAL)
    zones.insert(0, "market", market)
    zones.insert(1, "ticker", ticker)
    zones.insert(2, "bar", BAR)
    zones["detector_version"] = __version__

    path = result_path(market, ticker)
    path.parent.mkdir(parents=True, exist_ok=True)
    # сначала пишем во временный файл, чтобы при обрыве не остался битый
    tmp = path.with_suffix(".tmp")
    zones.to_parquet(tmp, index=False)
    tmp.rename(path)
    return f"{len(pieces)} кусков, {len(zones)} зон, стыки совпали"


def duration(seconds):
    return f"{seconds / 3600:.1f} ч" if seconds >= 3600 else f"{seconds / 60:.0f} мин"


def run(todo, scale):
    pieces = {(m, t): cut_pieces(load_bars(m, t), scale) for m, t in todo}
    n_pieces = sum(len(p) for p in pieces.values())
    total = sum(len(piece["bars"]) for p in pieces.values() for piece in p)
    print(f"Запас {BEFORE * scale} свечей до куска и {AFTER * scale} после. Кусков {n_pieces}, "
          f"свечей с запасами {total:,}, примерно {duration(total * 0.2 / WORKERS)} на {WORKERS} процессах.",
          flush=True)

    start = time.time()
    parts = {key: {} for key in pieces}
    # процессы запускаем с чистого листа, а не копией: копия после чтения parquet может зависнуть
    context = multiprocessing.get_context("forkserver")
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=context) as pool:
        jobs = {pool.submit(find_in_piece, key[0], piece): (key, k)
                for key, p in pieces.items() for k, piece in enumerate(p)}
        for job in as_completed(jobs):
            key, k = jobs[job]
            try:
                parts[key][k] = job.result()
            except Exception as error:
                print(f"{key[0]} {key[1]}, кусок {k}: ошибка — {error}", flush=True)
                continue
            if len(parts[key]) == len(pieces[key]):
                done = [parts[key][i] for i in range(len(pieces[key]))]
                message = save_instrument(key[0], key[1], done, pieces[key])
                print(f"{key[0]} {key[1]}: {message} ({duration(time.time() - start)} с начала)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--member", default=MEMBER, help="участник из config/instruments.yaml: vlad, enkira, sasha, iura")
    member = parser.parse_args().member

    config = load_instruments()
    tasks = [("futures", item["ticker"]) for item in futures_to_process(config, member, None)]
    tasks += [("stocks", item["ticker"]) for item in stocks_to_process(config, member, None)]

    missing = [str(source_path(m, t).relative_to(ROOT)) for m, t in tasks if not source_path(m, t).exists()]
    if missing:
        raise SystemExit("Нет файлов:\n  " + "\n  ".join(missing)
                         + f"\nСкачайте их: python -m src.data.pipeline --source disk --member {member}")

    todo = [(m, t) for m, t in tasks if not result_path(m, t).exists()]
    n_futures = sum(m == "futures" for m, _ in tasks)
    print(f"Фьючерсов: {n_futures}, акций: {len(tasks) - n_futures}, бар {BAR}. "
          f"Уже посчитано: {len(tasks) - len(todo)}.")

    for attempt in range(TRIES):
        if not todo:
            break
        if attempt > 0:
            print("Не записаны, считаю заново с запасами вдвое больше: "
                  + ", ".join(f"{m} {t}" for m, t in todo), flush=True)
        run(todo, scale=2 ** attempt)
        todo = [(m, t) for m, t in todo if not result_path(m, t).exists()]

    print("Готово." if not todo else "Не записаны: " + ", ".join(f"{m} {t}" for m, t in todo))


if __name__ == "__main__":
    main()
