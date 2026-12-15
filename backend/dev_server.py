"""Локальный просмотр без Telegram: python dev_server.py
Открой http://localhost:8090/app/?dev=1  (dev=id пользователя: 1 админ, 10 Арсен, 11 Лёша, 20 Паша)"""
import logging
import os
import sys
from pathlib import Path

os.environ["DEV_MODE"] = "1"
os.environ.setdefault("BOT_TOKEN", "dev")
os.environ["ADMIN_IDS"] = "1"
import config  # noqa: E402

config.DEV_MODE = True
from aiohttp import web  # noqa: E402

from api import Notifier, create_app  # noqa: E402
from db import DB  # noqa: E402
from fmt import add_days, today  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
logging.basicConfig(level=logging.INFO)


class PrintNotifier(Notifier):
    async def send(self, user_id, text, button=True):
        print(f"→ {user_id}: {text}")
        return True

    async def send_document(self, user_id, data, filename, caption):
        Path(filename).write_bytes(data)
        print(f"→ {user_id}: [PDF сохранён: {filename}] {caption}")
        return True

    async def send_bill(self, user_id, text, line_id, pay_url):
        print(f"→ {user_id}: СЧЁТ {text} [{pay_url}]")
        return True

    async def ask_paid_confirm(self, driver_id, text, line_id):
        print(f"→ {driver_id}: {text}")
        return True


def seed(db: DB):
    if db.user(1):
        return
    db.upsert_user(1, "Андрей", "admin", is_admin=True)
    for uid, name in [(10, "Арсен"), (11, "Лёша"), (20, "Паша"), (21, "Милана"), (22, "Ваня")]:
        db.upsert_user(uid, name, None, status="active")
    db.upsert_user(30, "Новенький", "newbie")
    for d, car in ((10, "Серый Passat"), (11, "Чёрная Октавия")):
        db.run("UPDATE users SET is_driver = 1 WHERE id = ?", d)
        db.ensure_driver_settings(d)
        db.run("UPDATE driver_settings SET car = ? WHERE user_id = ?", car, d)
    db.run("UPDATE driver_settings SET mode='fuel', distance='250', rate='6,5', price='2,5' WHERE user_id=11")
    db.run("UPDATE driver_settings SET pay_how='БНБ-Банк → ЕРИП → пополнение карты по номеру телефона', "
           "pay_number='375 29 000 00 00' WHERE user_id=10")
    t = today()
    for i in range(1, 4):
        d = add_days(t, -i).isoformat()
        for direction in ("to", "back"):
            trip = db.get_or_create_trip(10, d, direction)
            for uid in (1, 20, 21):
                db.run("INSERT INTO bookings (trip_id, user_id, booked_by, created_at) VALUES (?,?,?,0)", trip["id"], uid, uid)
            db.run("UPDATE trips SET status='departed', depart_time='07:40' WHERE id=?", trip["id"])
    trip = db.get_or_create_trip(10, t.isoformat(), "to")
    db.run("UPDATE trips SET depart_time='07:40' WHERE id=?", trip["id"])
    for uid in (20, 22):
        db.run("INSERT INTO bookings (trip_id, user_id, booked_by, created_at) VALUES (?,?,?,0)", trip["id"], uid, uid)


def main():
    db = DB(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "dev.db"))
    seed(db)
    app = create_app(db, PrintNotifier())
    docs = Path(__file__).resolve().parent.parent / "docs"

    async def index(_):
        return web.FileResponse(docs / "index.html")
    app.router.add_get("/app/", index)
    app.router.add_static("/app/", docs)
    web.run_app(app, host="127.0.0.1", port=8090)


if __name__ == "__main__":
    main()
