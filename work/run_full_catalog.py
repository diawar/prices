"""One full collection, followed by import into the local review desk."""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
DESK = "http://127.0.0.1:8765"
OUTPUT = ROOT / "outputs/competitors.csv"


def main():
    print(datetime.now().isoformat(timespec="seconds"), "Начат сбор каталогов конкурентов", flush=True)
    result = subprocess.run([
        sys.executable, "-u", str(ROOT / "catalog_parser.py"), "--shop", "all", "--resume",
        "--cache", str(ROOT / "work/catalog_full.sqlite"), "--over", str(ROOT / "work/ast3-p1.json"),
        "--output", str(OUTPUT)
    ], cwd=ROOT)
    if result.returncode:
        print("Сбор прерван или есть ошибки. Прогресс сохранён. Повторный запуск продолжит с кэша.", flush=True)
        return result.returncode
    try:
        with urlopen(DESK + "/api/queue?status=all", timeout=30) as response:
            filename = json.load(response)["filename"]
        if filename not in ("Directshop-GreenPrice-пример.csv", OUTPUT.name):
            print("В интерфейсе открыта другая выгрузка. Полный CSV готов:", OUTPUT, flush=True)
            return 0
        request = Request(DESK + "/api/import", data=OUTPUT.read_bytes(), headers={
            "Content-Type": "text/csv", "Origin": DESK, "X-Filename": OUTPUT.name
        })
        with urlopen(request, timeout=600) as response:
            if not json.load(response).get("ok"):
                raise ValueError("Интерфейс не подтвердил импорт")
    except (ValueError, OSError) as exc:
        print("Полный CSV готов, импорт не завершён:", exc, OUTPUT, flush=True)
        return 1
    print("Полный каталог загружен в интерфейс:", OUTPUT, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
