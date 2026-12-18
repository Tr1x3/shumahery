import datetime
import logging
import sqlite3
import time

log = logging.getLogger("db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,           -- telegram user id
    name        TEXT NOT NULL,
    username    TEXT,
    status      TEXT NOT NULL DEFAULT 'pending', -- pending | active | blocked
    is_admin    INTEGER NOT NULL DEFAULT 0,
    is_driver   INTEGER NOT NULL DEFAULT 0,
    notify      TEXT NOT NULL DEFAULT 'all',     -- all | mine
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS driver_settings (
    user_id            INTEGER PRIMARY KEY REFERENCES users(id),
    car                TEXT NOT NULL DEFAULT '',
    seats              INTEGER NOT NULL DEFAULT 4,
    mode               TEXT NOT NULL DEFAULT 'per_day',  -- per_day (Арсен) | fuel (Лёша)
    daily_cost_cents   INTEGER NOT NULL DEFAULT 1350,
    driver_counts_self INTEGER NOT NULL DEFAULT 1,
    distance           TEXT NOT NULL DEFAULT '',
    rate               TEXT NOT NULL DEFAULT '',
    price              TEXT NOT NULL DEFAULT '',
    driver_pays        INTEGER NOT NULL DEFAULT 0,
    pay_how            TEXT NOT NULL DEFAULT '',   -- как платить (текст)
    pay_number         TEXT NOT NULL DEFAULT '',   -- номер карты / телефона, копируется в один тап
    pay_url            TEXT NOT NULL DEFAULT ''    -- ссылка на оплату, {amount} заменяется суммой
);

-- Обычная неделя водителя: в какие дни и во сколько он ездит. Нет строки = ездит, время не задано.
CREATE TABLE IF NOT EXISTS driver_week (
    user_id    INTEGER NOT NULL REFERENCES users(id),
    weekday    INTEGER NOT NULL,             -- 0 = понедельник
    direction  TEXT NOT NULL,                -- to | back
    active     INTEGER NOT NULL DEFAULT 1,
    time       TEXT,                         -- HH:MM
    PRIMARY KEY (user_id, weekday, direction)
);

CREATE TABLE IF NOT EXISTS trips (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id    INTEGER NOT NULL REFERENCES users(id),
    date         TEXT NOT NULL,                -- YYYY-MM-DD
    direction    TEXT NOT NULL,                -- to | back
    depart_time  TEXT,                         -- HH:MM
    seats        INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'open', -- open | departed | cancelled
    departed_at  INTEGER,
    note         TEXT NOT NULL DEFAULT '',
    UNIQUE (driver_id, date, direction)
);

-- Где сейчас машина. Только пока поездка идёт; после «Завершить» строка удаляется.
CREATE TABLE IF NOT EXISTS trip_location (
    trip_id     INTEGER PRIMARY KEY REFERENCES trips(id) ON DELETE CASCADE,
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    accuracy    REAL,
    heading     REAL,
    updated_at  INTEGER NOT NULL
);

-- Включена ли у водителя трансляция геопозиции в Telegram. Координаты тут НЕ хранятся —
-- только до какого момента идёт трансляция и когда была последняя точка.
CREATE TABLE IF NOT EXISTS driver_live (
    user_id     INTEGER PRIMARY KEY REFERENCES users(id),
    live_until  INTEGER NOT NULL,
    seen_at     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id     INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    user_id     INTEGER REFERENCES users(id),
    guest_name  TEXT,
    booked_by   INTEGER NOT NULL,
    created_at  INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS bookings_trip_user ON bookings(trip_id, user_id) WHERE user_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS settlements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id    INTEGER NOT NULL,
    date_from    TEXT NOT NULL,
    date_to      TEXT NOT NULL,
    mode         TEXT NOT NULL,
    params       TEXT NOT NULL,
    total_cents  INTEGER NOT NULL,
    driver_cents INTEGER NOT NULL,
    created_at   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS settlement_lines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    settlement_id  INTEGER NOT NULL REFERENCES settlements(id) ON DELETE CASCADE,
    user_id        INTEGER,
    name           TEXT NOT NULL,
    rides          INTEGER NOT NULL,
    cents          INTEGER NOT NULL,
    details        TEXT NOT NULL,
    paid           INTEGER NOT NULL DEFAULT 0
);
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self.all("PRAGMA table_info(trips)")}
        if "finished_at" not in cols:  # «Завершить поездку»
            self.run("ALTER TABLE trips ADD COLUMN finished_at INTEGER")
        cols = {r["name"] for r in self.all("PRAGMA table_info(settlement_lines)")}
        if "claimed_at" not in cols:  # пассажир нажал «Я оплатил», водитель ещё не подтвердил
            self.run("ALTER TABLE settlement_lines ADD COLUMN claimed_at INTEGER")
        cols = {r["name"] for r in self.all("PRAGMA table_info(driver_settings)")}
        if "tracking" not in cols:  # показывать ли машину на карте; переключает админ
            self.run("ALTER TABLE driver_settings ADD COLUMN tracking INTEGER NOT NULL DEFAULT 1")
            # один раз при обновлении: Алексею (Лёше) отслеживание не нужно
            for u in self.all("SELECT u.id, u.name, d.mode FROM users u JOIN driver_settings d ON d.user_id = u.id "
                              "WHERE u.is_driver = 1"):
                name = u["name"].lower().replace("ё", "е")
                if u["mode"] == "fuel" or name.startswith(("алексей", "леша", "леха", "alex", "aleks", "lesha", "lyosha")):
                    self.set_tracking(u["id"], False)
                    log.info("Отслеживание выключено для водителя: %s", u["name"])

    # --- low level ---
    def all(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, *args) -> dict | None:
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def run(self, sql: str, *args) -> int:
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def sync_admins(self, admin_ids: list[int]) -> None:
        """Админ — ровно те, кто в ADMIN_IDS. У всех остальных права снимаются."""
        self.run("UPDATE users SET is_admin = 0")
        for uid in admin_ids:
            self.run("UPDATE users SET is_admin = 1, status = 'active' WHERE id = ?", uid)

    # --- users ---
    def user(self, uid: int) -> dict | None:
        return self.one("SELECT * FROM users WHERE id = ?", uid)

    def upsert_user(self, uid: int, name: str, username: str | None, status: str = "pending",
                    is_admin: bool = False) -> dict:
        existing = self.user(uid)
        if existing:
            self.run("UPDATE users SET username = ? WHERE id = ?", username, uid)
            if is_admin and (not existing["is_admin"] or existing["status"] != "active"):
                self.run("UPDATE users SET is_admin = 1, status = 'active' WHERE id = ?", uid)
        else:
            self.run(
                "INSERT INTO users (id, name, username, status, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                uid, name, username, "active" if is_admin else status, int(is_admin), int(time.time()),
            )
        return self.user(uid)

    def active_users(self) -> list[dict]:
        return self.all("SELECT * FROM users WHERE status = 'active' ORDER BY name")

    def drivers(self) -> list[dict]:
        return self.all(
            "SELECT u.*, d.seats, d.car, d.mode, d.tracking FROM users u JOIN driver_settings d ON d.user_id = u.id "
            "WHERE u.is_driver = 1 AND u.status = 'active' ORDER BY u.name"
        )

    def ensure_driver_settings(self, uid: int) -> dict:
        self.run("INSERT OR IGNORE INTO driver_settings (user_id) VALUES (?)", uid)
        return self.one("SELECT * FROM driver_settings WHERE user_id = ?", uid)

    def set_tracking(self, uid: int, on: bool) -> None:
        self.ensure_driver_settings(uid)
        self.run("UPDATE driver_settings SET tracking = ? WHERE user_id = ?", int(on), uid)
        if not on:  # уже сохранённое местоположение тоже убираем
            self.run("DELETE FROM trip_location WHERE trip_id IN (SELECT id FROM trips WHERE driver_id = ?)", uid)
            self.run("DELETE FROM driver_live WHERE user_id = ?", uid)

    # --- trips ---
    def trip(self, trip_id: int) -> dict | None:
        return self.one("SELECT * FROM trips WHERE id = ?", trip_id)

    def find_trip(self, driver_id: int, date: str, direction: str) -> dict | None:
        return self.one("SELECT * FROM trips WHERE driver_id = ? AND date = ? AND direction = ?",
                        driver_id, date, direction)

    def week_slot(self, driver_id: int, weekday: int, direction: str) -> dict:
        row = self.one("SELECT active, time FROM driver_week WHERE user_id = ? AND weekday = ? AND direction = ?",
                       driver_id, weekday, direction)
        return row or {"active": 1, "time": None}

    def slot_for_date(self, driver_id: int, date: str, direction: str) -> dict:
        return self.week_slot(driver_id, datetime.date.fromisoformat(date).weekday(), direction)

    def get_or_create_trip(self, driver_id: int, date: str, direction: str) -> dict:
        trip = self.find_trip(driver_id, date, direction)
        if trip:
            return trip
        seats = self.ensure_driver_settings(driver_id)["seats"]
        slot = self.slot_for_date(driver_id, date, direction)
        self.run("INSERT INTO trips (driver_id, date, direction, seats, depart_time, status) VALUES (?,?,?,?,?,?)",
                 driver_id, date, direction, seats, slot["time"], "open" if slot["active"] else "cancelled")
        return self.find_trip(driver_id, date, direction)

    def passengers(self, trip_id: int) -> list[dict]:
        return self.all(
            "SELECT b.id AS booking_id, b.user_id, b.guest_name, b.booked_by, b.created_at, "
            "COALESCE(u.name, b.guest_name) AS name, u.username "
            "FROM bookings b LEFT JOIN users u ON u.id = b.user_id WHERE b.trip_id = ? ORDER BY b.created_at, b.id",
            trip_id,
        )
