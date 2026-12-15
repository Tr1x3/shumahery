"""Запуск: python main.py

Бот + API в одном процессе. Наружу API выставляется через Tailscale Funnel:
адрес вида https://имя-сервера.tailXXXX.ts.net определяется сам.
"""
import asyncio
import json
import logging
import os
import shutil
import sys
from pathlib import Path

from aiogram import Bot
from aiohttp import web

import config
from api import Service, create_app
from bot import AppLink, BotNotifier, build_dispatcher, set_menu_button
from db import DB

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


def tailscale_exe() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    win = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tailscale" / "tailscale.exe"
    return str(win) if win.exists() else None


async def _run(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, "timeout"
    return proc.returncode, out.decode(errors="ignore")


async def tailscale_funnel() -> str:
    """Включает Funnel на порт API и возвращает публичный https-адрес сервера."""
    exe = tailscale_exe()
    if not exe:
        sys.exit("Не найден Tailscale. Установи его на сервер или впиши PUBLIC_URL в .env")
    code, out = await _run(exe, "status", "--json")
    if code != 0:
        sys.exit(f"Tailscale не запущен: {out.strip()[:300]}")
    dns = (json.loads(out).get("Self") or {}).get("DNSName", "").rstrip(".")
    if not dns:
        sys.exit("Tailscale не сообщил имя сервера. Включи MagicDNS в админке Tailscale")
    code, out = await _run(exe, "funnel", "--bg", str(config.PORT))
    if code != 0:
        log.error("Funnel не включился:\n%s", out.strip())
        sys.exit("Включи Funnel по ссылке выше (один раз в админке Tailscale) и запусти снова")
    return f"https://{dns}"


async def main():
    if not config.BOT_TOKEN:
        sys.exit("Заполни BOT_TOKEN в backend/.env (см. .env.example)")
    if not config.ADMIN_IDS:
        sys.exit("Заполни ADMIN_IDS в backend/.env — свой Telegram id")

    db = DB(config.DB_PATH)
    bot = Bot(config.BOT_TOKEN)
    link = AppLink()
    notifier = BotNotifier(bot, link)
    svc = Service(db, notifier)
    app = create_app(db, notifier, svc)
    if DOCS_DIR.exists():  # запасной вариант: приложение раздаётся прямо с сервера по /app/
        async def app_index(_):
            return web.FileResponse(DOCS_DIR / "index.html")
        app.router.add_get("/app/", app_index)
        app.router.add_static("/app/", DOCS_DIR)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, config.HOST, config.PORT).start()
    log.info("API слушает http://%s:%s", config.HOST, config.PORT)

    if not link.api_url:
        link.api_url = await tailscale_funnel()
    log.info("Публичный адрес API: %s", link.api_url)
    await set_menu_button(bot, link)
    try:
        await bot.set_my_short_description("Арсен и Лёша подвозят общажных в колледж. Бронь мест и счета.")
        await bot.set_my_description("Шумахеры 🏁\n\nБронируй место в машине, смотри, кто едет и во сколько выезд. "
                                     "Водитель отмечает «выехал» — тебе приходит сообщение. "
                                     "В конце недели — счёт с реквизитами.\n\nДоступ только по приглашению: нажми «Старт».")
    except Exception as e:  # noqa: BLE001
        log.warning("Не удалось обновить описание бота: %s", e)

    me = await bot.get_me()
    log.info("Бот @%s запущен", me.username)
    dp = build_dispatcher(db, svc, notifier)
    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
