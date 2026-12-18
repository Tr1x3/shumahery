"""Журнал пропусков: доступ, список группы, часы и отметки. Общий для API и бота."""
import calendar
import io
import re
import secrets
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config
from db import DB
from reasons import SHEETS, excused

MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август",
          "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
# Часов по умолчанию: пн–пт 8, сб 4, вс 0. Как только староста поменяет — запоминается для этого дня недели.
WEEKDAY_HOURS = [8, 8, 8, 8, 8, 4, 0]
MAX_HOURS = 12


class JournalError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def today() -> date:
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def parse_date(value) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise JournalError("Неверная дата") from None


def parse_sheet(value) -> str:
    sheet = value or "color"
    if sheet not in SHEETS:
        raise JournalError("Неизвестный отчёт")
    return sheet


def parse_month(value) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(value or ""))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise JournalError("Неверный месяц")
    return int(m.group(1)), int(m.group(2))


def clean_name(raw: str) -> str:
    return re.sub(r"\s+", " ", str(raw or "")).strip()[:80]


def sort_key(name: str) -> str:
    return name.casefold().replace("ё", "е")


class Journal:
    def __init__(self, db: DB):
        self.db = db

    # ───────────────────────────── доступ
    @staticmethod
    def is_admin(uid: int) -> bool:
        return uid in config.ADMIN_IDS

    def has_access(self, uid: int) -> bool:
        return self.is_admin(uid) or self.db.one("SELECT 1 FROM members WHERE user_id = ?", uid) is not None

    def touch(self, user: dict, name: str) -> None:
        now = int(time.time())
        if self.is_admin(user["id"]) and not self.db.one("SELECT 1 FROM members WHERE user_id = ?", user["id"]):
            self.db.run("INSERT INTO members (user_id, name, username, added_at) VALUES (?, ?, ?, ?)",
                        user["id"], name, user.get("username"), now)
        self.db.run("UPDATE members SET name = ?, username = ?, seen_at = ? WHERE user_id = ?",
                    name, user.get("username"), now, user["id"])

    def create_invite(self, by: int) -> str:
        if not self.is_admin(by):
            raise JournalError("Приглашать может только владелец журнала", 403)
        code = secrets.token_urlsafe(9)
        self.db.run("INSERT INTO invites (code, created_by, created_at) VALUES (?, ?, ?)", code, by, int(time.time()))
        return code

    def redeem_invite(self, code: str, user: dict, name: str) -> str:
        """ok / already / used / expired / invalid"""
        if self.has_access(user["id"]):
            return "already"
        inv = self.db.one("SELECT * FROM invites WHERE code = ?", code)
        if not inv:
            return "invalid"
        if inv["used_by"]:
            return "used"
        if time.time() - inv["created_at"] > config.INVITE_DAYS * 86400:
            return "expired"
        now = int(time.time())
        self.db.run("UPDATE invites SET used_by = ?, used_at = ? WHERE code = ?", user["id"], now, code)
        self.db.run("INSERT OR REPLACE INTO members (user_id, name, username, added_by, added_at) VALUES (?, ?, ?, ?, ?)",
                    user["id"], name, user.get("username"), inv["created_by"], now)
        return "ok"

    def access(self) -> dict:
        members = self.db.q("SELECT user_id, name, username, seen_at FROM members ORDER BY added_at")
        for m in members:
            m["admin"] = self.is_admin(m["user_id"])
        cutoff = int(time.time()) - config.INVITE_DAYS * 86400
        invites = self.db.q("SELECT code, created_at FROM invites WHERE used_by IS NULL AND created_at > ? "
                            "ORDER BY created_at DESC", cutoff)
        return {"members": members, "invites": invites}

    def remove_member(self, by: int, uid: int) -> None:
        if not self.is_admin(by):
            raise JournalError("Забирать доступ может только владелец журнала", 403)
        if self.is_admin(uid):
            raise JournalError("Владельца журнала убрать нельзя")
        self.db.run("DELETE FROM members WHERE user_id = ?", uid)

    def revoke_invite(self, by: int, code: str) -> None:
        if not self.is_admin(by):
            raise JournalError("Только владелец журнала", 403)
        self.db.run("DELETE FROM invites WHERE code = ? AND used_by IS NULL", code)

    # ───────────────────────────── группа
    def group(self) -> str:
        return self.db.get("group", config.GROUP)

    def set_group(self, value: str) -> None:
        value = clean_name(value)[:20]
        if not value:
            raise JournalError("Укажи номер группы")
        self.db.put("group", value)

    def students(self, include_ids: set[int] | None = None) -> list[dict]:
        rows = self.db.q("SELECT id, name, active FROM students")
        rows = [r for r in rows if r["active"] or (include_ids and r["id"] in include_ids)]
        return sorted(rows, key=lambda r: sort_key(r["name"]))

    def add_students(self, names) -> int:
        if isinstance(names, str):
            names = names.splitlines()
        known = {sort_key(r["name"]): r for r in self.db.q("SELECT id, name, active FROM students")}
        added = 0
        for raw in names:
            name = clean_name(re.sub(r"^\s*\d+[.)]?\s+", "", str(raw)))  # «1. Иванов…» → «Иванов…»
            if not name:
                continue
            old = known.get(sort_key(name))
            if old:
                if not old["active"]:
                    self.db.run("UPDATE students SET active = 1 WHERE id = ?", old["id"])
                    added += 1
                continue
            self.db.run("INSERT INTO students (name, created_at) VALUES (?, ?)", name, int(time.time()))
            known[sort_key(name)] = {"active": 1}
            added += 1
        return added

    def _student(self, sid) -> dict:
        row = self.db.one("SELECT * FROM students WHERE id = ?", int(sid or 0))
        if not row:
            raise JournalError("Нет такого учащегося", 404)
        return row

    def rename_student(self, sid, name: str) -> None:
        self._student(sid)
        name = clean_name(name)
        if not name:
            raise JournalError("Имя не может быть пустым")
        self.db.run("UPDATE students SET name = ? WHERE id = ?", name, int(sid))

    def remove_student(self, sid) -> None:
        """Убираем из списка, но прошлые пропуски остаются в таблицах тех месяцев."""
        self._student(sid)
        self.db.run("UPDATE students SET active = 0 WHERE id = ?", int(sid))

    def import_xlsx(self, data: bytes) -> list[str]:
        """Берёт ФИО из таблицы (столбец «ФИО» — как в ведомости)."""
        from openpyxl import load_workbook
        try:
            ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        except Exception:  # noqa: BLE001
            raise JournalError("Не получилось открыть файл. Нужна таблица .xlsx") from None
        names, col, started = [], None, False
        for row in ws.iter_rows(values_only=True):
            cells = [str(v).strip() if v is not None else "" for v in row]
            if col is None:
                for i, v in enumerate(cells):
                    if v.casefold() in ("фио", "ф.и.о.", "фамилия имя отчество"):
                        col = i
                        break
                continue
            v = cells[col] if col < len(cells) else ""
            if v.casefold().startswith("итого"):
                break
            if len(v.split()) >= 2 and not re.search(r"\d| - ", v):
                names.append(clean_name(v))
                started = True
            elif started and not v:
                break
        if not names:
            raise JournalError("В файле не нашёл столбец «ФИО» со списком")
        return names

    # ───────────────────────────── часы дня
    def day_hours(self, sheet: str, d: date) -> int:
        row = self.db.one("SELECT hours FROM day_hours WHERE sheet = ? AND date = ?", sheet, d.isoformat())
        if row:
            return row["hours"]
        wd = d.weekday()
        return int(self.db.get(f"{sheet}:wd{wd}", self.db.get(f"wd{wd}", str(WEEKDAY_HOURS[wd]))))

    def set_day_hours(self, sheet: str, d: date, hours) -> int:
        hours = int(hours)
        if not 0 <= hours <= MAX_HOURS:
            raise JournalError(f"Часов в день — от 0 до {MAX_HOURS}")
        old = self.day_hours(sheet, d)
        self.db.run("INSERT INTO day_hours (sheet, date, hours) VALUES (?, ?, ?) "
                    "ON CONFLICT(sheet, date) DO UPDATE SET hours = excluded.hours", sheet, d.isoformat(), hours)
        self.db.put(f"{sheet}:wd{d.weekday()}", hours)  # следующий такой же день недели начнётся с этого числа
        if hours:  # кто отсутствовал весь день — отсутствовал весь день и с новым числом часов
            self.db.run("UPDATE marks SET hours = ? WHERE sheet = ? AND date = ? AND hours = ?", hours, sheet, d.isoformat(), old)
            self.db.run("UPDATE marks SET hours = ? WHERE sheet = ? AND date = ? AND hours > ?", hours, sheet, d.isoformat(), hours)
        return hours

    # ───────────────────────────── отметки
    def day(self, sheet: str, d: date) -> dict:
        marks = {m["student_id"]: m for m in self.db.q(
            "SELECT student_id, hours, reason, comment FROM marks WHERE sheet = ? AND date = ?", sheet, d.isoformat())}
        students = [{"id": s["id"], "name": s["name"], "mark": marks.get(s["id"])}
                    for s in self.students(set(marks))]
        return {"date": d.isoformat(), "sheet": sheet, "hours": self.day_hours(sheet, d), "students": students}

    def set_mark(self, by: int, body: dict) -> None:
        sheet = parse_sheet(body.get("sheet"))
        student = self._student(body.get("student_id"))
        d = parse_date(body.get("date"))
        hours = int(body.get("hours") or 0)
        if hours <= 0:
            return self.clear_mark(sheet, student["id"], d)
        if hours > MAX_HOURS:
            raise JournalError(f"Не больше {MAX_HOURS} часов в день")
        reason = body.get("reason") or "unknown"
        if reason not in {r["key"] for r in SHEETS[sheet]}:
            raise JournalError("Неизвестная причина")
        comment = clean_name(body.get("comment", ""))[:120]
        self.db.run(
            "INSERT INTO marks (sheet, student_id, date, hours, reason, comment, updated_by, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(sheet, student_id, date) DO UPDATE SET hours=excluded.hours, reason=excluded.reason, "
            "comment=excluded.comment, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            sheet, student["id"], d.isoformat(), hours, reason, comment, by, int(time.time()))

    def clear_mark(self, sheet: str, sid, d: date) -> None:
        self.db.run("DELETE FROM marks WHERE sheet = ? AND student_id = ? AND date = ?", sheet, int(sid), d.isoformat())

    def week(self, sheet: str, d: date) -> list[dict]:
        """Пн–сб недели с датой d: сколько отсутствовало в каждый день."""
        monday = d - timedelta(days=d.weekday())
        days = [monday + timedelta(days=i) for i in range(6)]
        counts = {r["date"]: r["n"] for r in self.db.q(
            "SELECT date, COUNT(*) n FROM marks WHERE sheet = ? AND date BETWEEN ? AND ? GROUP BY date",
            sheet, days[0].isoformat(), days[-1].isoformat())}
        return [{"date": x.isoformat(), "absent": counts.get(x.isoformat(), 0)} for x in days]

    def month(self, sheet: str, year: int, month: int) -> dict:
        n = calendar.monthrange(year, month)[1]
        first, last = date(year, month, 1), date(year, month, n)
        rows = self.db.q("SELECT student_id, date, hours, reason, comment FROM marks WHERE sheet = ? AND date BETWEEN ? AND ?",
                         sheet, first.isoformat(), last.isoformat())
        by_student: dict[int, dict] = {}
        for r in rows:
            by_student.setdefault(r["student_id"], {})[int(r["date"][8:])] = {
                "h": r["hours"], "r": r["reason"], "c": r["comment"]}
        students = []
        for s in self.students(set(by_student)):
            marks = by_student.get(s["id"], {})
            total = sum(m["h"] for m in marks.values())
            unexcused = sum(m["h"] for m in marks.values() if excused(m["r"]) is False)
            unknown = sum(m["h"] for m in marks.values() if excused(m["r"]) is None)
            students.append({"id": s["id"], "name": s["name"], "marks": marks,
                             "total": total, "unexcused": unexcused, "unknown": unknown,
                             "excused": total - unexcused - unknown})
        return {
            "month": f"{year:04d}-{month:02d}", "title": f"{MONTHS[month - 1]} {year}", "days": n,
            "first_weekday": first.weekday(), "students": students,
            "total": sum(s["total"] for s in students),
            "excused": sum(s["excused"] for s in students),
            "unexcused": sum(s["unexcused"] for s in students),
            "unknown": sum(s["unknown"] for s in students),
        }

    def export(self, year: int, month: int, kind: str) -> tuple[bytes, str]:
        from excel import build
        data = self.month(kind, year, month)
        if not data["students"]:
            raise JournalError("В списке группы пока никого нет")
        group = self.group()
        content = build(kind, year, month, group, data["students"])
        name = MONTHS[month - 1]
        filename = f"{name}_{group}.xlsx" if kind == "color" else f"{month}. Пропуски_{name}_{year}.xlsx"
        return content, filename

    @staticmethod
    def reasons() -> dict[str, list[dict]]:
        return {sheet: [{"key": r["key"], "label": r["label"], "color": r["ui"]} for r in items]
                for sheet, items in SHEETS.items()}
