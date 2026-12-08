"""
Объединение датасетов 1H всех инструментов в один общий.

Каждый участник готовит свои датасеты (prepare_dataset.py) и кладёт файлы
<SYM>_1hour_consolidations_v3.2.parquet в папку datasets/ (внутри checkpoint_ml_1h).
Скрипт склеивает их, добавляет группу инструмента и сортирует по моменту формирования.

Запуск из папки checkpoint_ml_1h:
    python detector/merge_datasets.py
    → datasets/all_1hour_consolidations_v3.2.parquet
"""
import argparse
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
DEFAULT_DIR = HERE.parent / "datasets"

# Группы фьючерсов проекта (как в config/instruments.yaml репозитория команды).
GROUPS = {
    **dict.fromkeys(["ES", "NQ", "YM", "RTY", "NKD"], "indices"),
    **dict.fromkeys(["GC", "SI", "HG", "PL", "PA"], "metals"),
    **dict.fromkeys(["6J", "6B", "6A", "6S"], "currencies"),
    **dict.fromkeys(["ZN", "ZF", "ZT", "ZB", "TN", "UB", "Z3N"], "bonds"),
    **dict.fromkeys(["CL", "NG", "BZ", "RB", "HO"], "energy"),
    **dict.fromkeys(["ZC", "ZS", "ZW", "ZM", "ZL", "LE", "HE", "GF"], "agriculture"),
}


def main():
    ap = argparse.ArgumentParser(description="Общий датасет консолидаций 1H")
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="папка с <SYM>_1hour_consolidations_v3.2.parquet")
    ap.add_argument("--out", type=Path, help="итоговый файл (по умолчанию <dir>/all_1hour_consolidations_v3.2.parquet)")
    a = ap.parse_args()
    files = sorted(f for f in a.dir.glob("*_1hour_consolidations_v3.2.parquet") if not f.name.startswith("all_"))
    if not files:
        raise SystemExit(f"в {a.dir} нет файлов *_1hour_consolidations_v3.2.parquet")
    d = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    d.insert(1, "group", d["symbol"].map(GROUPS).fillna("other"))
    d = d.sort_values(["formed_time", "symbol"]).reset_index(drop=True)
    out = a.out or a.dir / "all_1hour_consolidations_v3.2.parquet"
    d.to_parquet(out, index=False)
    print(f"{len(files)} инструментов, {len(d)} консолидаций, Long {d.target.mean():.0%} → {out}")
    print(d.groupby(["group", "symbol"]).target.agg(консолидаций="size", доля_Long="mean").round(2).to_string())


if __name__ == "__main__":
    main()
