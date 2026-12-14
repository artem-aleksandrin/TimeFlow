from pathlib import Path
import sys

APP_NAME = "TimeFlow"
APP_VERSION = "1.0.0"


def data_directory() -> Path:
    """Каталог данных рядом с EXE либо в корне исходного проекта."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    path = base / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_directory() / "timeflow.db"
