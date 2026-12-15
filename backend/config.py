"""Настройки читаются из файла backend/.env (см. .env.example)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file() -> None:
    env = BASE_DIR / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()


def _int_list(value: str) -> list[int]:
    return [int(x) for x in value.replace(" ", "").split(",") if x]


BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
# Админ — только этот Telegram id (можно несколько через запятую). Права админа задаются
# только здесь: из приложения их не выдать и не забрать.
ADMIN_IDS = _int_list(os.environ.get("ADMIN_IDS", ""))

# Адрес мини-приложения на GitHub Pages, например https://name.github.io/shumahery/
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").rstrip("/") + "/"
# Публичный HTTPS-адрес сервера. Пусто — берётся из Tailscale (Funnel включается сам).
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8080"))
DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "data.db"))
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Minsk")
CURRENCY = os.environ.get("CURRENCY", "BYN")

# Сколько дней вперёд могут бронировать обычные пассажиры и админ
BOOK_AHEAD_DAYS = int(os.environ.get("BOOK_AHEAD_DAYS", "1"))
ADMIN_AHEAD_DAYS = int(os.environ.get("ADMIN_AHEAD_DAYS", "14"))
# Дни, когда ездят: 0=пн ... 6=вс
WORK_DAYS = _int_list(os.environ.get("WORK_DAYS", "0,1,2,3,4,5"))

DIRECTIONS = {
    "to": os.environ.get("DIR_TO_LABEL", "В колледж"),
    "back": os.environ.get("DIR_BACK_LABEL", "В общагу"),
}

# Только для локальной проверки: разрешает заголовок X-Dev-User без Telegram
DEV_MODE = os.environ.get("DEV_MODE", "0") == "1"
