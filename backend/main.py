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
LOCK_PATH = Path(__file__).resolve().parent / ".bot.lock"
ALREADY_RUNNING = 3  # код выхода: копия уже работает, start-server не перезапускает


def single_instance():
    """Держит файловую блокировку, пока процесс жив. Вторая копия бота сразу выходит."""
    handle = open(LOCK_PATH, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.error("Бот уже запущен в другом окне или сессии. Останови ту копию (Ctrl+C) "
                  "или найди её: pgrep -af 'python main.py'")
        sys.exit(ALREADY_RUNNING)
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle  # не закрывать: блокировка живёт, пока открыт файл


def tailscale_exe() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    win = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tailscale" / "tailscale.exe"
    return str(win) if win.exists() else None


async def _run(*args: str, timeout: float = 20, echo: bool = False) -> tuple[int, str]:
    """Запускает команду. echo=True — сразу печатает её вывод (там может быть ссылка)."""
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    lines: list[str] = []

    async def pump():
        async for raw in proc.stdout:
            line = raw.decode(errors="ignore").rstrip()
            lines.append(line)
            if echo and line.strip():
                log.info("tailscale: %s", line)
        await proc.wait()

    try:
        await asyncio.wait_for(pump(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, "\n".join(lines + ["(не дождался ответа)"])
    return proc.returncode, "\n".join(lines)


FUNNEL_PORTS = (443, 8443, 10000)  # Funnel умеет только эти внешние порты


def _funnel_slot(status: dict, dns: str, local_port: int) -> int | None:
    """Внешний порт Funnel для бота: уже наш или свободный. Чужие не трогаем."""
    tcp = status.get("TCP") or {}
    web_cfg = status.get("Web") or {}
    for port in FUNNEL_PORTS:
        handlers = (web_cfg.get(f"{dns}:{port}") or {}).get("Handlers") or {}
        proxy = str((handlers.get("/") or {}).get("Proxy", ""))
        if proxy.rstrip("/").endswith(f":{local_port}"):
            return port  # уже настроено на нас
    for port in FUNNEL_PORTS:
        if str(port) not in tcp:
            return port
    return None


async def tailscale_funnel(local_port: int) -> str:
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
    code, out = await _run(exe, "serve", "status", "--json")
    try:
        status = json.loads(out) if code == 0 and out.strip().startswith("{") else {}
    except ValueError:
        status = {}
    port = _funnel_slot(status, dns, local_port)
    if port is None:
        sys.exit("Все порты Funnel (443, 8443, 10000) заняты другими сервисами. Освободи один или задай PUBLIC_URL")
    if port != 443:
        log.info("Порт 443 в Funnel занят другим сервисом — не трогаю его, беру %s", port)
    log.info("Включаю Funnel: https порт %s → 127.0.0.1:%s", port, local_port)
    # Если Funnel в сети ещё не разрешён, tailscale печатает ссылку и ждёт — даём 3 минуты
    code, out = await _run(exe, "funnel", "--bg", f"--https={port}", str(local_port), timeout=180, echo=True)
    if code != 0:
        log.error("Funnel не включился. Вывод tailscale:\n%s", out.strip() or "(пусто)")
        if "access denied" in out.lower() or "permission" in out.lower():
            sys.exit("Нет прав на Funnel. Выполни один раз: sudo tailscale set --operator=$USER")
        sys.exit("Открой ссылку из вывода выше и разреши Funnel (один раз), потом бот перезапустится сам.\n"
                 f"Можно и вручную: tailscale funnel --bg --https={port} {local_port}")
    return f"https://{dns}" + ("" if port == 443 else f":{port}")


async def main():
    if not config.BOT_TOKEN:
        sys.exit("Заполни BOT_TOKEN в backend/.env (см. .env.example)")
    if not config.ADMIN_IDS:
        sys.exit("Заполни ADMIN_IDS в backend/.env — свой Telegram id")

    _lock = single_instance()  # noqa: F841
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

    runner = web.AppRunner(app, access_log=None)  # сканеры интернета не засоряют лог
    await runner.setup()
    port = None
    for candidate in range(config.PORT, config.PORT + 20):
        try:
            await web.TCPSite(runner, config.HOST, candidate).start()
            port = candidate
            break
        except OSError:
            log.warning("Порт %s занят другой программой, пробую следующий", candidate)
    if port is None:
        sys.exit(f"Порты {config.PORT}–{config.PORT + 19} заняты. Поменяй PORT в backend/.env")
    log.info("API слушает http://%s:%s", config.HOST, port)

    if not link.api_url:
        link.api_url = await tailscale_funnel(port)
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
        # edited_message нужен для трансляции геопозиции — её точки приходят правками сообщения
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
