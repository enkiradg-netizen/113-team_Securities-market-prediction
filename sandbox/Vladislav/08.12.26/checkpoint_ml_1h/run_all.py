"""
Вся работа папки checkpoint_ml_1h одной командой — для одного участника.

    двойной клик по run_all.command (Mac) или run_all.bat (Windows) — спросит имя и пароль от диска
    python run_all.py                 # то же из терминала
    python run_all.py --name iura     # без вопроса об имени

Что делает (сначала по участнику, потом по всем):
  1. Данные: по всем фьючерсам команды проверяет raw_data_here/; чего нет — скачивает с общего диска команды
     (Hetzner Storage Box) часовые бары по контрактам в raw_data_here/<КОД>/ одним заходом, пароль спрашивает один раз.
     Что уже есть (контракты или склеенный ряд) — не перекачивает.
  2. Фьючерсы участника: склейка контрактов, консолидации, датасеты:
       datasets/<имя>_1hour_consolidations_v3.2.parquet  — датасет участника (все его фьючерсы)
       datasets/<КОД>_1hour_consolidations_v3.2.parquet  — по каждому фьючерсу
  3. Снимки консолидаций участника: datasets/snapshots/.
  4. Ноутбук на данных участника: notebooks/checkpoint_ml_1h_<имя>.ipynb и .html.
  5. Остальные фьючерсы команды: склейка и датасеты.
  6. Общий датасет и ноутбук по всем: total/total_1hour_consolidations_v3.2.parquet, total/checkpoint_ml_1h_total.ipynb и .html.
     (--only-me — только шаги 1–4 по участнику.)
  В конце печатает итоги на тесте и список файлов, которые нужно прислать.

Доступ к диску: общий логин команды вписан в скрипт (DISK_LOGIN), пароль спрашивается при скачивании — его выдаёт
владелец диска. Чтобы не вводить пароль, можно указать в .env путь к файлу-ключу: STORAGE_BOX_KEY=~/.ssh/hse_disk.
Библиотеки Python: если их нет, при первом запуске скрипт сам создаёт окружение checkpoint_ml_1h/.venv и ставит
туда requirements.txt (системный Python не трогает).
Скачивание идёт программой rsync (на Mac и Linux есть), а если её нет (Windows) — через SFTP (pip install paramiko).
"""
import argparse, getpass, json, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "detector"))
RAW, DATASETS, NOTEBOOKS, TOTAL = HERE / "raw_data_here", HERE / "datasets", HERE / "notebooks", HERE / "total"
REMOTE_BARS = "raw/futures/bars/1hour"          # путь к часовым барам на диске (для логина команды)
DISK_LOGIN = "u707079-sub1@u707079-sub1.your-storagebox.de"   # общий логин команды; пароль спрашивается при скачивании

TEAM = {   # как в config/instruments.yaml репозитория, раздел team
    "vlad": ["ES", "NQ", "YM", "RTY", "NKD", "GC", "SI", "HG", "PL", "PA"],
    "enkira": ["6J", "6B", "6A", "6S", "ZC", "ZS", "ZW", "ZM", "ZL", "LE", "HE", "GF"],
    "sasha": ["ZN", "ZF", "ZT", "ZB", "TN", "UB", "Z3N"],
    "iura": ["CL", "NG", "BZ", "RB", "HO"],
}


def say(msg: str):
    print(f"\n=== {msg}", flush=True)


# ---------------------------------------------------------------- доступ к диску
def read_env() -> dict:
    """STORAGE_BOX и STORAGE_BOX_KEY: из окружения или из ближайшего .env (эта папка и выше)."""
    env = {k: os.environ[k] for k in ("STORAGE_BOX", "STORAGE_BOX_KEY") if os.environ.get(k)}
    for d in [HERE, *HERE.parents]:
        f = d / ".env"
        if f.is_file():
            for line in f.read_text(encoding="utf-8").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            if env.get("STORAGE_BOX"):
                break
    return env


def storage_box(env: dict) -> str:
    """Логин диска: из STORAGE_BOX (окружение или .env), иначе общий логин команды."""
    box = env.get("STORAGE_BOX", "")
    return box if box and "XXXXXX" not in box else DISK_LOGIN


def key_file(env: dict) -> Path | None:
    key = env.get("STORAGE_BOX_KEY")
    if not key:
        return None
    p = Path(key).expanduser()
    if not p.is_file():
        raise SystemExit(f"Нет файла-ключа {p} (STORAGE_BOX_KEY в .env).")
    return p


def remote_root(box: str) -> str:
    """Логин команды (…-subX) видит только папку data, главный аккаунт — весь диск."""
    return "" if "-sub" in box.split("@")[0] else "data/"


def download_rsync(box: str, key: Path | None, codes: list):
    """Одно подключение (пароль один раз): из папки баров 1H на диске берём только подпапки нужных фьючерсов.
    Опции подобраны так, чтобы работали и со старым rsync из macOS, и с openrsync."""
    ssh = "ssh -p 23 -o StrictHostKeyChecking=accept-new" + (f' -i "{key}" -o IdentitiesOnly=yes' if key else "")
    filters = [f for c in codes for f in (f"--include={c}/", f"--include={c}/*")] + ["--exclude=*"]
    cmd = ["rsync", "-a", "--progress", "-e", ssh, *filters, f"{box}:{remote_root(box)}{REMOTE_BARS}/", f"{RAW}/"]
    if subprocess.run(cmd).returncode != 0:
        raise SystemExit("rsync завершился с ошибкой: проверьте пароль и интернет, затем запустите ещё раз.")


def download_sftp(box: str, key: Path | None, codes: list):
    try:
        import paramiko
    except ImportError:
        raise SystemExit("Нет rsync и нет paramiko. Установите: pip install paramiko — или скачайте данные через WinSCP "
                         "(SFTP, порт 23) в raw_data_here/ и запустите с --no-download.")
    user, host = box.split("@", 1)
    t = paramiko.Transport((host, 23))
    if key:
        t.connect(username=user, pkey=paramiko.PKey.from_path(key) if hasattr(paramiko.PKey, "from_path") else paramiko.RSAKey.from_private_key_file(str(key)))
    else:
        t.connect(username=user, password=getpass.getpass(f"Пароль для {box}: "))
    sftp = paramiko.SFTPClient.from_transport(t)
    for c in codes:
        rdir = f"{remote_root(box)}{REMOTE_BARS}/{c}"
        try:
            names = sftp.listdir(rdir)
        except IOError:
            print(f"  {c}: на диске нет папки {rdir}"); continue
        (RAW / c).mkdir(parents=True, exist_ok=True)
        for n in names:
            sftp.get(f"{rdir}/{n}", str(RAW / c / n))
        print(f"  {c}: {len(names)} файлов")
    sftp.close(); t.close()


def has_local(code: str) -> bool:
    folder = RAW / code
    return (folder.is_dir() and any(f.suffix in (".csv", ".parquet") for f in folder.iterdir())) or \
        any(f.suffix in (".csv", ".parquet") for f in RAW.glob(f"{code}_*"))


# ---------------------------------------------------------------- шаги
def get_data(codes: list, allow_download: bool) -> list:
    """Чего нет в raw_data_here — скачивает с диска одним заходом (пароль один раз). Возвращает коды, по которым данные есть."""
    missing = [c for c in codes if not has_local(c)]
    print(f"  уже есть в raw_data_here: {', '.join(c for c in codes if c not in missing) or '—'}")
    print(f"  нужно скачать: {', '.join(missing) or '—'}")
    if missing and allow_download:
        env = read_env(); box = storage_box(env); key = key_file(env)
        print(f"Скачиваю с общего диска часовые бары по контрактам → raw_data_here/")
        print("Введите пароль от диска, когда его спросят (символы при вводе не отображаются).")
        (download_rsync if shutil.which("rsync") else download_sftp)(box, key, missing)
    return [c for c in codes if has_local(c)]


def build_codes(codes: list) -> list:
    """Склейка (если нужна) и датасет консолидаций по каждому фьючерсу. Возвращает обработанные коды."""
    from prepare_dataset import prepare, prepare_stitched, is_data_file
    done = []
    for c in codes:
        folder = RAW / c
        if folder.is_dir() and any(is_data_file(f) for f in folder.iterdir()):
            prepare(folder, DATASETS, c)
        else:
            prepare_stitched(sorted(f for f in RAW.glob(f"{c}_*") if is_data_file(f))[0], DATASETS, c)
        done.append(c)
    return done


def snapshots(codes: list):
    for c in codes:
        subprocess.run([sys.executable, str(HERE / "detector" / "plot_consolidations.py"), "--symbol", c, "--n", "6"], check=True)


def run_notebook(dataset_file: str, out: Path, note: str) -> Path:
    """Копия основного ноутбука на заданном датасете: исполнить, сохранить .ipynb и .html, напечатать итог на тесте."""
    import nbformat
    from nbclient import NotebookClient
    from nbconvert import HTMLExporter
    nb = nbformat.read(NOTEBOOKS / "checkpoint_ml_1h.ipynb", as_version=4)
    for cell in nb.cells:
        if cell.cell_type == "code" and "DATASET_FILE = 'all_1hour_consolidations_v3.2.parquet'" in cell.source:
            cell.source = cell.source.replace("DATASET_FILE = 'all_1hour_consolidations_v3.2.parquet'", f"DATASET_FILE = '{dataset_file}'")
            break
    else:
        raise SystemExit("В ноутбуке не найдена строка DATASET_FILE — проверьте notebooks/checkpoint_ml_1h.ipynb.")
    nb.cells.insert(0, nbformat.v4.new_markdown_cell(note))
    out.parent.mkdir(parents=True, exist_ok=True)
    NotebookClient(nb, timeout=1800, kernel_name="python3", resources={"metadata": {"path": str(NOTEBOOKS)}}).execute()
    nbformat.write(nb, out)
    html, _ = HTMLExporter().from_notebook_node(nb)
    out.with_suffix(".html").write_text(html, encoding="utf-8")
    print(f"  {out.relative_to(HERE)} и .html")
    for cell in nb.cells:
        for o in cell.get("outputs", []):
            text = o.get("data", {}).get("text/plain", "")
            if "95% ДИ ROC-AUC" in text:
                print("\nИтог на тесте (последние 30% по времени):\n" + text)
    return out


NOTE = ("> **Ноутбук исполнен на данных {who}: {codes} (1H).** Таблицы и графики посчитаны по этим данным. "
        "Текстовые выводы ниже написаны по данным индексов и металлов — их нужно сверить с цифрами в таблицах и переписать.")


NEEDED = ["numpy", "pandas", "pyarrow", "sklearn", "matplotlib", "nbformat", "nbclient", "nbconvert", "ipykernel"]


VENV = HERE / ".venv"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_packages():
    """Если в текущем Python есть все библиотеки — работаем в нём. Иначе один раз создаём своё окружение
    checkpoint_ml_1h/.venv, ставим туда requirements.txt и перезапускаем скрипт уже в нём
    (системный Python и Homebrew не трогаем)."""
    import importlib.util
    if all(importlib.util.find_spec(m) for m in NEEDED):
        return
    if Path(sys.prefix).resolve() == VENV.resolve():
        raise SystemExit("В окружении .venv не хватает библиотек. Удалите папку .venv и запустите снова.")
    py = venv_python()
    if not py.exists():
        say("0. Первый запуск: создаю окружение Python в папке .venv и ставлю библиотеки — пара минут")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--upgrade", "pip"], check=False)
    r = subprocess.run([str(py), "-m", "pip", "install", "-q", "-r", str(HERE / "requirements.txt")])
    if r.returncode != 0:
        raise SystemExit("Не удалось установить библиотеки в .venv. Проверьте интернет и запустите ещё раз.")
    sys.exit(subprocess.run([str(py), str(Path(__file__).resolve()), *sys.argv[1:]]).returncode)


def main():
    ensure_packages()
    ap = argparse.ArgumentParser(description="Вся работа checkpoint_ml_1h: сначала по участнику, потом по всем")
    ap.add_argument("--name", choices=list(TEAM), help="имя участника")
    ap.add_argument("--no-download", action="store_true", help="не качать с диска, брать только то, что уже в raw_data_here/")
    ap.add_argument("--only-me", action="store_true", help="только данные участника, без общего анализа по всем")
    a = ap.parse_args()
    name = a.name
    while name not in TEAM:
        name = input(f"Ваше имя ({', '.join(TEAM)}): ").strip().lower()
    mine = TEAM[name]
    others = [] if a.only_me else [c for m, cs in TEAM.items() if m != name for c in cs]
    print(f"Участник {name}: фьючерсы {', '.join(mine)}. Таймфрейм 1H.")
    if others:
        print("Потом — общий анализ по всем фьючерсам команды.")

    say("1. Данные (чего нет — скачиваю с диска, что есть — беру как есть)")
    have = get_data(mine + others, not a.no_download)
    lost = [c for c in mine if c not in have]
    if lost:
        raise SystemExit(f"Нет данных для ваших фьючерсов {lost}: положите их в raw_data_here/ (см. raw_data_here/README.md) "
                         f"или запустите без --no-download.")
    others = [c for c in others if c in have]

    from merge_datasets import combine
    say(f"2. Ваши фьючерсы: склейка и датасет консолидаций")
    build_codes(mine)
    combine(DATASETS, mine, name)
    say("3. Снимки ваших консолидаций")
    snapshots(mine)
    say("4. Анализ моделей на ваших данных")
    nb = run_notebook(f"{name}_1hour_consolidations_v3.2.parquet", NOTEBOOKS / f"checkpoint_ml_1h_{name}.ipynb",
                      NOTE.format(who=f"участника {name}", codes=", ".join(mine)))

    total_nb = None
    if others:
        say("5. Все фьючерсы команды: склейка и датасеты")
        everyone = mine + build_codes(others)
        say("6. Общий датасет и анализ по всем")
        merged = combine(DATASETS, everyone, "total")
        TOTAL.mkdir(exist_ok=True)
        shutil.copy(merged, TOTAL / merged.name)
        total_nb = run_notebook("total_1hour_consolidations_v3.2.parquet", TOTAL / "checkpoint_ml_1h_total.ipynb",
                                NOTE.format(who=f"всей команды ({len(everyone)} фьючерсов)", codes=", ".join(everyone)))

    say("Готово. Пришлите Владиславу:")
    print(f"  datasets/{name}_1hour_consolidations_v3.2.parquet   — ваш датасет")
    print(f"  notebooks/{nb.with_suffix('.html').name}            — анализ моделей на ваших данных")
    print("  Снимки ваших консолидаций для проверки глазами: datasets/snapshots/")
    if total_nb:
        print(f"Общий анализ по всем: total/{total_nb.with_suffix('.html').name}, общий датасет: total/total_1hour_consolidations_v3.2.parquet")


if __name__ == "__main__":
    main()
