"""
Объединение датасетов 1H по инструментам в один файл.

Порядок работы команды:
  1. Каждый участник собирает датасеты по своим фьючерсам (prepare_dataset.py) — получает свой датасет
     <участник>_1hour_consolidations_v3.2.parquet (его делает prepare_dataset.py --name <участник>).
  2. Потом файлы всех участников собираются в одну папку datasets/ и объединяются в общий:

Запуск из папки checkpoint_ml_1h:
    python detector/merge_datasets.py                              # все <КОД>_1hour_*.parquet → all_1hour_consolidations_v3.2.parquet
    python detector/merge_datasets.py --symbols CL NG --name iura  # только эти фьючерсы → iura_1hour_consolidations_v3.2.parquet
"""
import argparse, re
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
DEFAULT_DIR = HERE.parent / "datasets"
SYMBOL_FILE = re.compile(r"^([A-Z0-9]+)_1hour_consolidations_v3\.2\.parquet$")   # файлы по одному фьючерсу (код заглавными)

# Группы фьючерсов проекта (как в config/instruments.yaml репозитория команды).
GROUPS = {
    **dict.fromkeys(["ES", "NQ", "YM", "RTY", "NKD"], "indices"),
    **dict.fromkeys(["GC", "SI", "HG", "PL", "PA"], "metals"),
    **dict.fromkeys(["6J", "6B", "6A", "6S"], "currencies"),
    **dict.fromkeys(["ZN", "ZF", "ZT", "ZB", "TN", "UB", "Z3N"], "bonds"),
    **dict.fromkeys(["CL", "NG", "BZ", "RB", "HO"], "energy"),
    **dict.fromkeys(["ZC", "ZS", "ZW", "ZM", "ZL", "LE", "HE", "GF"], "agriculture"),
}


def combine(folder: Path, symbols=None, name: str = "all") -> Path:
    """Склеивает датасеты фьючерсов из folder (все или только symbols) в <name>_1hour_consolidations_v3.2.parquet."""
    files = {SYMBOL_FILE.match(f.name).group(1): f for f in folder.glob("*_1hour_consolidations_v3.2.parquet") if SYMBOL_FILE.match(f.name)}
    if symbols:
        missing = [s for s in symbols if s not in files]
        if missing:
            raise SystemExit(f"в {folder} нет датасетов для {missing}")
        files = {s: files[s] for s in symbols}
    if not files:
        raise SystemExit(f"в {folder} нет файлов <КОД>_1hour_consolidations_v3.2.parquet")
    d = pd.concat([pd.read_parquet(f) for f in files.values()], ignore_index=True)
    d.insert(1, "group", d["symbol"].map(GROUPS).fillna("other"))
    d = d.sort_values(["formed_time", "symbol"]).reset_index(drop=True)
    out = folder / f"{name}_1hour_consolidations_v3.2.parquet"
    d.to_parquet(out, index=False)
    print(f"{name}: {len(files)} инструментов ({', '.join(sorted(files))}), {len(d)} консолидаций, Long {d.target.mean():.0%} → {out.name}")
    return out


def main():
    ap = argparse.ArgumentParser(description="Объединение датасетов консолидаций 1H")
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="папка с <КОД>_1hour_consolidations_v3.2.parquet")
    ap.add_argument("--symbols", nargs="*", help="какие фьючерсы взять (по умолчанию все)")
    ap.add_argument("--name", default="all", help="имя итогового файла: <name>_1hour_consolidations_v3.2.parquet (по умолчанию all)")
    a = ap.parse_args()
    combine(a.dir, a.symbols, a.name)


if __name__ == "__main__":
    main()
