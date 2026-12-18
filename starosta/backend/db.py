"""SQLite. Всё хранится только на сервере, в файле data.db."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS members (
    user_id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT,
    added_by INTEGER, added_at INTEGER NOT NULL, seen_at INTEGER
);
CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY, created_by INTEGER NOT NULL, created_at INTEGER NOT NULL,
    used_by INTEGER, used_at INTEGER
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL
);
-- sheet: color — рабочий отчёт, final — итоговый. Они ведутся независимо.
CREATE TABLE IF NOT EXISTS day_hours (
    sheet TEXT NOT NULL, date TEXT NOT NULL, hours INTEGER NOT NULL, PRIMARY KEY (sheet, date)
);
CREATE TABLE IF NOT EXISTS marks (
    sheet TEXT NOT NULL,
    student_id INTEGER NOT NULL REFERENCES students(id),
    date TEXT NOT NULL, hours INTEGER NOT NULL, reason TEXT NOT NULL, comment TEXT NOT NULL DEFAULT '',
    updated_by INTEGER, updated_at INTEGER NOT NULL,
    PRIMARY KEY (sheet, student_id, date)
);
CREATE INDEX IF NOT EXISTS marks_date ON marks(date);
"""

# Раньше отчёт был один на обе таблицы: копируем его в оба, дальше каждый сам по себе
SPLIT = """
BEGIN IMMEDIATE;
ALTER TABLE marks RENAME TO marks_old;
ALTER TABLE day_hours RENAME TO day_hours_old;
DROP INDEX IF EXISTS marks_date;
""" + SCHEMA + """
INSERT INTO marks (sheet, student_id, date, hours, reason, comment, updated_by, updated_at)
    SELECT 'color', student_id, date, hours, reason, comment, updated_by, updated_at FROM marks_old;
INSERT INTO marks (sheet, student_id, date, hours, reason, comment, updated_by, updated_at)
    SELECT 'final', student_id, date, hours,
           CASE reason WHEN 'skip' THEN 'unexcused' WHEN 'unknown' THEN 'unknown' ELSE 'excused' END,
           comment, updated_by, updated_at FROM marks_old;
INSERT INTO day_hours (sheet, date, hours) SELECT 'color', date, hours FROM day_hours_old;
INSERT INTO day_hours (sheet, date, hours) SELECT 'final', date, hours FROM day_hours_old;
DROP TABLE marks_old;
DROP TABLE day_hours_old;
COMMIT;
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        cols = {r["name"] for r in self.q("PRAGMA table_info(marks)")}
        if cols and "sheet" not in cols:
            try:
                self.conn.executescript(SPLIT)
            except sqlite3.Error:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                raise
        self.conn.executescript(SCHEMA)

    def q(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def run(self, sql: str, *args):
        return self.conn.execute(sql, args)

    def get(self, key: str, default: str = "") -> str:
        row = self.one("SELECT value FROM settings WHERE key = ?", key)
        return row["value"] if row else default

    def put(self, key: str, value) -> None:
        self.run("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 key, str(value))
