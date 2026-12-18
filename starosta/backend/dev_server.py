"""Локальный просмотр без Telegram: python dev_server.py [путь к базе]
Открой http://localhost:8091/?dev=1  (1 — владелец, 2 — приглашённый, 3 — без доступа).
Имена — выдуманные."""
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path

os.environ["DEV_MODE"] = "1"
os.environ["BOT_TOKEN"] = "dev"
os.environ["ADMIN_IDS"] = "1"
os.environ.setdefault("GROUP", "254")
import config  # noqa: E402

config.DEV_MODE = True
from aiohttp import web  # noqa: E402

from api import Notifier, create_app  # noqa: E402
from db import DB  # noqa: E402
from journal import Journal, today  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
logging.basicConfig(level=logging.INFO)
FAKE = ["Абрамов Кирилл Андреевич", "Белова Софья Денисовна", "Волков Артём Игоревич", "Гончарова Ева Павловна",
        "Дмитриев Лев Сергеевич", "Егорова Алиса Максимовна", "Жуков Марк Олегович", "Зайцева Вера Ильинична",
        "Ильин Тимур Романович", "Козлова Дарья Евгеньевна", "Лебедев Глеб Артёмович", "Морозова Ника Викторовна",
        "Новиков Савелий Антонович", "Орлова Полина Юрьевна"]


class SaveNotifier(Notifier):
    bot_username = "starosta_dev_bot"

    async def send_document(self, user_id, data, filename, caption):
        Path(filename).write_bytes(data)
        print(f"→ {user_id}: {filename} ({len(data)} байт) — {caption}")
        return True


def seed(j: Journal):
    if j.students():
        return
    j.add_students(FAKE)
    j.db.run("INSERT OR IGNORE INTO members (user_id, name, added_at) VALUES (2, 'Маша', 0)")
    ids = [s["id"] for s in j.students()]
    t = today()
    plan = [(0, 1, 8, "skip", "2 трпо"), (0, 2, 6, "sick", ""), (3, 2, 4, "unknown", ""), (5, 3, 8, "statement", ""),
            (7, 4, 8, "military", ""), (2, 6, 2, "skip", "опоздал"), (9, 1, 8, "building", ""), (11, 0, 8, "skip", ""),
            (4, 0, 4, "unknown", ""), (12, 5, 6, "sick", "справка до пятницы")]
    for who, back, hours, reason, comment in plan:
        d = t - timedelta(days=back)
        if d.weekday() == 6:
            continue
        j.set_mark(1, {"student_id": ids[who], "date": d.isoformat(), "hours": hours, "reason": reason, "comment": comment})
    j.set_mark(1, {"sheet": "final", "student_id": ids[1], "date": t.isoformat(), "hours": 6, "reason": "excused"})


def main():
    j = Journal(DB(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "dev.db")))
    seed(j)
    web.run_app(create_app(j, SaveNotifier()), host="127.0.0.1", port=8091)


if __name__ == "__main__":
    main()
