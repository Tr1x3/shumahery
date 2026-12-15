from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config

TZ = ZoneInfo(config.TIMEZONE)
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def now() -> datetime:
    return datetime.now(TZ)


def today() -> date:
    return now().date()


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def fmt_date(value) -> str:
    d = parse_date(value) if isinstance(value, str) else value
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}"


def fmt_day_word(value) -> str:
    d = parse_date(value) if isinstance(value, str) else value
    delta = (d - today()).days
    if delta == 0:
        return f"сегодня ({fmt_date(d)})"
    if delta == 1:
        return f"завтра ({fmt_date(d)})"
    return fmt_date(d)


def fmt_period(a: str, b: str) -> str:
    return f"{fmt_date(a)} — {fmt_date(b)}"


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}{cents // 100},{cents % 100:02d} {config.CURRENCY}"


def direction_label(direction: str) -> str:
    return config.DIRECTIONS.get(direction, direction)
