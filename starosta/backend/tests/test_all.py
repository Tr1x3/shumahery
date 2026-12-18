"""python -m pytest tests  (из папки starosta/backend)"""
import io
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["BOT_TOKEN"] = "123:TEST"
os.environ["ADMIN_IDS"] = "1"

import config  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from api import Notifier, create_app  # noqa: E402
from auth import sign_init_data  # noqa: E402
from db import DB  # noqa: E402
from excel import build  # noqa: E402
from journal import Journal, JournalError  # noqa: E402

config.BOT_TOKEN = "123:TEST"
config.ADMIN_IDS = [1]
NAMES = ["Петров Пётр Петрович", "Алексеева Анна Игоревна", "Ёлкин Егор Олегович", "Борисов Борис Ильич"]


class FakeNotifier(Notifier):
    bot_username = "test_bot"

    def __init__(self):
        self.files = []

    async def send_document(self, user_id, data, filename, caption):
        self.files.append((user_id, filename, data))
        return True


@pytest.fixture
def j(tmp_path):
    return Journal(DB(str(tmp_path / "t.db")))


def auth(uid, name="Тест"):
    return {"Authorization": "tma " + sign_init_data({"id": uid, "first_name": name}, "123:TEST")}


# ───────────────────────────────────────── журнал
def test_students_sorted_and_deduplicated(j):
    assert j.add_students("1. Петров Пётр Петрович\nАлексеева Анна Игоревна\n\n  петров  пётр петрович ") == 2
    j.add_students(["Ёлкин Егор Олегович", "Борисов Борис Ильич"])
    assert [s["name"] for s in j.students()] == ["Алексеева Анна Игоревна", "Борисов Борис Ильич",
                                                 "Ёлкин Егор Олегович", "Петров Пётр Петрович"]


def test_day_hours_default_and_remembered(j):
    from datetime import date
    mon, sat = date(2026, 12, 14), date(2026, 12, 19)
    assert j.day_hours("color", mon) == 8 and j.day_hours("color", sat) == 4
    j.add_students(NAMES)
    sid = j.students()[0]["id"]
    j.set_mark(1, {"student_id": sid, "date": "2026-12-14", "hours": 8, "reason": "skip"})
    j.set_day_hours("color", mon, 6)  # отсутствовал весь день — и при 6 часах весь день
    assert j.day("color", mon)["students"][0]["mark"]["hours"] == 6
    assert j.day_hours("color", date(2026, 12, 21)) == 6  # следующий понедельник начинается с 6
    with pytest.raises(JournalError):
        j.set_day_hours("color", mon, 20)


def test_marks_month_totals(j):
    j.add_students(NAMES)
    a, b = j.students()[0]["id"], j.students()[1]["id"]
    j.set_mark(1, {"student_id": a, "date": "2026-12-01", "hours": 8, "reason": "skip", "comment": "2 трпо"})
    j.set_mark(1, {"student_id": a, "date": "2026-12-02", "hours": 6, "reason": "sick"})
    j.set_mark(1, {"student_id": b, "date": "2026-12-03", "hours": 4, "reason": "unknown"})
    j.set_mark(1, {"student_id": b, "date": "2026-12-04", "hours": 5, "reason": "statement"})
    m = j.month("color", 2026, 12)
    sa = next(s for s in m["students"] if s["id"] == a)
    assert sa["total"] == 14 and sa["unexcused"] == 8 and sa["marks"][1]["c"] == "2 трпо"
    assert m["total"] == 23 and m["unexcused"] == 8 and m["unknown"] == 4 and m["excused"] == 11
    j.set_mark(1, {"student_id": a, "date": "2026-12-01", "hours": 0})  # 0 часов — был
    assert 1 not in next(s for s in j.month("color", 2026, 12)["students"] if s["id"] == a)["marks"]
    with pytest.raises(JournalError):
        j.set_mark(1, {"student_id": a, "date": "2026-12-01", "hours": 4, "reason": "nope"})


def test_removed_student_stays_in_old_month(j):
    j.add_students(NAMES)
    sid = j.students()[0]["id"]
    j.set_mark(1, {"student_id": sid, "date": "2026-11-10", "hours": 8, "reason": "skip"})
    j.remove_student(sid)
    assert sid not in [s["id"] for s in j.students()]
    assert sid in [s["id"] for s in j.month("color", 2026, 11)["students"]]
    assert sid not in [s["id"] for s in j.month("color", 2026, 12)["students"]]


def test_invites(j):
    code = j.create_invite(1)
    with pytest.raises(JournalError):
        j.create_invite(5)  # не владелец
    assert not j.has_access(5)
    assert j.redeem_invite(code, {"id": 5}, "Маша") == "ok"
    assert j.has_access(5)
    assert j.redeem_invite(code, {"id": 6}, "Вася") == "used"
    assert j.redeem_invite("nope", {"id": 6}, "Вася") == "invalid"
    j.db.run("UPDATE invites SET created_at = 0")
    assert j.redeem_invite(j.create_invite(1), {"id": 6}, "Вася") == "ok"  # новая ссылка — свежая
    old = j.create_invite(1)
    j.db.run("UPDATE invites SET created_at = 0 WHERE code = ?", old)
    assert j.redeem_invite(old, {"id": 7}, "Коля") == "expired"
    j.remove_member(1, 5)
    assert not j.has_access(5)
    with pytest.raises(JournalError):
        j.remove_member(6, 1)


# ───────────────────────────────────────── Excel
def _students(j):
    j.add_students(NAMES)
    ids = [s["id"] for s in j.students()]
    j.set_mark(1, {"student_id": ids[0], "date": "2026-12-01", "hours": 7, "reason": "sick"})
    j.set_mark(1, {"student_id": ids[0], "date": "2026-12-02", "hours": 8, "reason": "skip", "comment": "2 трпо"})
    j.set_mark(1, {"student_id": ids[1], "date": "2026-12-05", "hours": 4, "reason": "unknown"})
    return j.month("color", 2026, 12)["students"]


def test_excel_color_layout(j):
    ws = load_workbook(io.BytesIO(build("color", 2026, 12, "254", _students(j)))).active
    assert ws.title == "Декабрь"
    assert ws["A1"].value == "Ведомость учета часов, пропущенных учащимися группы №254 за Декабрь 2026 года"
    assert ws["B3"].value == "ФИО" and ws["C3"].value == "Декабрь" and ws["AH3"].value == "Теоретическое обучение"
    assert [ws.cell(4, c).value for c in (3, 33, 34, 35, 36)] == [1, 31, "Ув", "Н/у", "Всего"]
    assert ws["B5"].value == "Алексеева Анна Игоревна" and ws["A5"].value == 1
    assert ws["C5"].value == 7 and ws["C5"].fill.fgColor.rgb == "FF5B9BD5"
    assert ws["D5"].value == 8 and ws["D5"].fill.fgColor.rgb == "FFC00000" and "2 трпо" in ws["D5"].comment.text
    assert ws["AI5"].value == 8 and ws["AJ5"].value == "=SUM(C5:AG5)" and ws["AH5"].value == "=AJ5-AI5"
    assert ws["H6"].fill.fgColor.rgb == "FF262626"  # 6 декабря — воскресенье
    assert ws["G6"].value == 4 and ws["AI6"].value is None and ws["AH6"].value == "=AJ6-AI6-4"  # «не знаю» — ни ув, ни н/у
    assert ws["B9"].value == "Итого" and ws["AJ9"].value == "=SUM(AJ5:AJ8)"
    assert ws["B10"].value == "фиолетовый - не знаю" and ws["B11"].value == "красный - прогул"
    assert ws.page_setup.orientation == "landscape"


def test_excel_final_layout(j):
    ws = load_workbook(io.BytesIO(build("final", 2026, 12, "254", _students(j)))).active
    assert ws["C5"].value == 7 and ws["C5"].fill.fill_type is None
    assert ws["D5"].comment is None
    assert ws["G4"].fill.fgColor.rgb == "FFF2F2F2"  # 5 декабря — суббота
    assert ws["B9"].value == "Итого" and ws["B10"].value is None
    assert ws["AF4"].value == 30 and ws["AG4"].value == 31


def test_excel_short_month_and_import_roundtrip(j):
    students = _students(j)
    ws = load_workbook(io.BytesIO(build("final", 2026, 2, "254", students))).active
    assert ws.cell(4, 30).value == 28 and ws.cell(4, 31).value is None
    data = build("color", 2026, 12, "254", students)
    assert j.import_xlsx(data) == [s["name"] for s in students]  # список группы из ведомости


# ───────────────────────────────────────── API
async def test_api_flow(tmp_path):
    j = Journal(DB(str(tmp_path / "a.db")))
    n = FakeNotifier()
    client = TestClient(TestServer(create_app(j, n)))
    await client.start_server()
    try:
        async def call(uid, path, body=None, expect=200):
            r = await (client.post(path, json=body, headers=auth(uid)) if body is not None
                       else client.get(path, headers=auth(uid)))
            data = await r.json()
            assert r.status == expect, (path, r.status, data)
            return data

        assert (await client.get("/api/me")).status == 401
        assert (await call(5, "/api/me", expect=403))["id"] == 5
        me = await call(1, "/api/me")
        assert me["admin"] and len(me["reasons"]["color"]) == 6 and len(me["reasons"]["final"]) == 3
        await call(1, "/api/students/add", {"names": "\n".join(NAMES)})
        day = await call(1, "/api/day?date=2026-12-16")
        assert day["hours"] == 8 and len(day["students"]) == 4 and len(day["week"]) == 6
        sid = day["students"][0]["id"]
        await call(1, "/api/mark", {"student_id": sid, "date": "2026-12-16", "hours": 8, "reason": "skip"})
        await call(1, "/api/day/hours", {"date": "2026-12-16", "hours": 6})
        day = await call(1, "/api/day?date=2026-12-16")
        assert day["students"][0]["mark"]["hours"] == 6 and day["week"][2]["absent"] == 1
        month = await call(1, "/api/month?month=2026-12")
        assert month["total"] == 6 and month["title"] == "Декабрь 2026"
        await call(1, "/api/export", {"month": "2026-12", "kind": "final"})
        assert n.files[-1][1] == "12. Пропуски_Декабрь_2026.xlsx"
        await call(1, "/api/group", {"group": "255"})
        await call(1, "/api/export", {"month": "2026-12", "kind": "color"})
        assert n.files[-1][1] == "Декабрь_255.xlsx"
        await call(1, "/api/mark/clear", {"student_id": sid, "date": "2026-12-16"})
        assert (await call(1, "/api/month?month=2026-12"))["total"] == 0

        inv = await call(1, "/api/access/invite", {})
        assert inv["link"] == f"https://t.me/test_bot?start=inv_{inv['code']}"
        assert j.redeem_invite(inv["code"], {"id": 5}, "Маша") == "ok"
        assert (await call(5, "/api/me"))["admin"] is False
        await call(5, "/api/access", expect=403)
        await call(5, "/api/access/invite", {}, expect=403)
        members = (await call(1, "/api/access"))["members"]
        assert {m["user_id"] for m in members} == {1, 5}
        await call(1, "/api/access/remove", {"user_id": 5})
        await call(5, "/api/me", expect=403)
        await call(1, "/api/mark", {"student_id": 999, "date": "2026-12-16", "hours": 2}, expect=404)
        await call(1, "/api/day?date=вчера", expect=400)
    finally:
        await client.close()


def test_two_reports_are_independent(j):
    from datetime import date
    j.add_students(NAMES)
    sid, d = j.students()[0]["id"], date(2026, 12, 14)
    j.set_mark(1, {"sheet": "color", "student_id": sid, "date": "2026-12-14", "hours": 8, "reason": "sick"})
    assert j.month("final", 2026, 12)["total"] == 0
    j.set_mark(1, {"sheet": "final", "student_id": sid, "date": "2026-12-14", "hours": 2, "reason": "unexcused"})
    j.set_day_hours("color", d, 6)
    assert j.day("color", d)["students"][0]["mark"]["hours"] == 6
    assert j.day("final", d)["students"][0]["mark"]["hours"] == 2 and j.day_hours("final", d) == 8
    j.clear_mark("color", sid, d)
    assert j.month("color", 2026, 12)["total"] == 0 and j.month("final", 2026, 12)["unexcused"] == 2
    ws = load_workbook(io.BytesIO(j.export(2026, 12, "final")[0])).active
    assert ws["P5"].value == 2 and ws["AI5"].value == 2
    for bad in ({"sheet": "final", "reason": "sick"}, {"sheet": "nope", "reason": "unknown"}):
        with pytest.raises(JournalError):
            j.set_mark(1, {**bad, "student_id": sid, "date": "2026-12-14", "hours": 2})


def test_old_database_is_copied_into_both_reports(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
        CREATE TABLE day_hours (date TEXT PRIMARY KEY, hours INTEGER NOT NULL);
        CREATE TABLE marks (student_id INTEGER NOT NULL REFERENCES students(id), date TEXT NOT NULL,
            hours INTEGER NOT NULL, reason TEXT NOT NULL, comment TEXT NOT NULL DEFAULT '',
            updated_by INTEGER, updated_at INTEGER NOT NULL, PRIMARY KEY (student_id, date));
        CREATE INDEX marks_date ON marks(date);
        INSERT INTO settings VALUES ('wd0', '7');
        INSERT INTO students VALUES (1, 'Петров Пётр', 1, 0);
        INSERT INTO day_hours VALUES ('2026-12-15', 5);
        INSERT INTO marks VALUES (1, '2026-12-14', 7, 'skip', '2 трпо', 1, 0), (1, '2026-12-15', 5, 'sick', '', 1, 0),
                                 (1, '2026-12-16', 4, 'unknown', '', 1, 0);
    """)
    c.commit()
    c.close()
    for _ in range(2):  # второй запуск ничего не дублирует
        j = Journal(DB(path))
        for sheet in ("color", "final"):
            m = j.month(sheet, 2026, 12)
            assert (m["total"], m["excused"], m["unexcused"], m["unknown"]) == (16, 5, 7, 4)
            assert m["students"][0]["marks"][14]["c"] == "2 трпо"
        j.db.conn.close()
    from datetime import date
    j = Journal(DB(path))
    assert j.day_hours("final", date(2026, 12, 15)) == 5 and j.day_hours("color", date(2026, 12, 21)) == 7
