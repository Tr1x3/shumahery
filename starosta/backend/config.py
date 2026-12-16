"""Настройки читаются из starosta/backend/.env (см. .env.example)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR.parent / "web"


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

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
# Права выдавать и забирать доступ — только у этих Telegram id. Из приложения их не поменять.
ADMIN_IDS = [int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x]
GROUP = os.environ.get("GROUP", "")
# Публичный HTTPS-адрес. Пусто — берётся из Tailscale (Funnel включается сам).
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8810"))
DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "data.db"))
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Minsk")
INVITE_DAYS = 7  # сколько живёт ссылка-приглашение

# Только для локальной проверки: разрешает заголовок X-Dev-User без Telegram
DEV_MODE = os.environ.get("DEV_MODE", "0") == "1"
