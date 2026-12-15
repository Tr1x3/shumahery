"""Расчёт, кто сколько должен водителю.

На вход — список состоявшихся поездок (legs) водителя за период:
    {"date": "2026-12-14", "direction": "to"|"back",
     "passengers": [{"key": "u123"|"g:паша", "user_id": 123|None, "name": "Паша"}]}

Два способа, у каждого водителя свой:

per_day (как считает Арсен):
    У дня фиксированная цена (13,5). Считаем все поездки за день: каждый пассажир
    в каждой поездке — одна единица, водитель тоже (по одной за каждую свою поездку).
    Цена дня делится на число единиц, каждый платит за свои. Дни складываются.

fuel (как в приложении Лёши «На солярку»):
    Сумма за период = пробег × расход/100 × цена литра. Она делится поровну на все
    поездки, доля каждой поездки — поровну между её пассажирами (и водителем, если
    он тоже скидывается). Поездка без пассажиров — за счёт водителя. Всё в копейках,
    остатки раскидываются по копейке, как у Лёши.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

DIR_ORDER = {"to": 0, "back": 1}


def parse_positive(value, maximum: float) -> Decimal | None:
    """Как positive() у Лёши: число > 0, до 3 знаков после запятой, запятая или точка."""
    text = str(value if value is not None else "").strip()
    if not re.fullmatch(r"\d+(?:[.,]\d{1,3})?", text):
        return None
    number = Decimal(text.replace(",", "."))
    return number if 0 < number <= Decimal(str(maximum)) else None


def _sorted_legs(legs: list[dict]) -> list[dict]:
    return sorted(legs, key=lambda l: (l["date"], DIR_ORDER.get(l["direction"], 9)))


def _person(people: OrderedDict, p: dict) -> dict:
    if p["key"] not in people:
        people[p["key"]] = {"key": p["key"], "user_id": p.get("user_id"), "name": p["name"],
                            "cents": 0, "exact": Decimal(0), "rides": []}
    return people[p["key"]]


def _finish(people: OrderedDict, total: int, driver: int, extra: dict) -> dict:
    rows = []
    for person in people.values():
        person.pop("exact", None)
        person["ride_count"] = len(person["rides"])
        rows.append(person)
    rows.sort(key=lambda r: r["name"].lower())
    return {"total_cents": total, "driver_cents": driver, "people": rows, **extra}


def calc_per_day(legs: list[dict], daily_cost_cents: int, driver_counts_self: bool = True) -> dict:
    people: OrderedDict = OrderedDict()
    days = OrderedDict()
    for leg in _sorted_legs(legs):
        days.setdefault(leg["date"], []).append(leg)

    total = 0
    day_rows = []
    for date, day_legs in days.items():
        cost = Decimal(daily_cost_cents)
        total += daily_cost_cents
        units = {}
        driver_units = len(day_legs) if driver_counts_self else 0
        for leg in day_legs:
            for p in leg["passengers"]:
                person = _person(people, p)
                person["rides"].append({"date": date, "direction": leg["direction"]})
                units[p["key"]] = units.get(p["key"], 0) + 1
        all_units = sum(units.values()) + driver_units
        if not units:
            day_rows.append({"date": date, "units": all_units, "unit_cents": None, "trips": len(day_legs)})
            continue
        unit = cost / all_units
        for key, count in units.items():
            people[key]["exact"] += unit * count
        day_rows.append({"date": date, "units": all_units, "trips": len(day_legs),
                         "unit_cents": float(unit.quantize(Decimal("0.01"), ROUND_HALF_UP))})

    for person in people.values():
        person["cents"] = int(person["exact"].quantize(Decimal(1), ROUND_HALF_UP))
    driver = total - sum(p["cents"] for p in people.values())
    return _finish(people, total, driver, {"mode": "per_day", "days": day_rows,
                                           "daily_cost_cents": daily_cost_cents})


def calc_fuel(legs: list[dict], distance, rate, price, driver_pays: bool = False) -> dict:
    d = parse_positive(distance, 100000)
    r = parse_positive(rate, 100)
    p = parse_positive(price, 1000)
    if d is None or r is None or p is None:
        raise ValueError("Укажи пробег, расход и цену литра (числа больше нуля)")

    def scaled(x: Decimal) -> int:
        return int((x * 1000).to_integral_value(ROUND_HALF_UP))

    # пробег × расход/100 × цена, в копейках: d*r*p (BYN*100/100)
    total = (scaled(d) * scaled(r) * scaled(p) + 500_000_000) // 1_000_000_000
    legs = _sorted_legs(legs)
    people: OrderedDict = OrderedDict()
    driver = 0
    n = len(legs)
    for index, leg in enumerate(legs):
        leg_cents = total // n + (1 if index < total % n else 0)
        names = leg["passengers"]
        if not names:
            driver += leg_cents
            continue
        payers = len(names) + (1 if driver_pays else 0)
        share, remainder = divmod(leg_cents, payers)
        if driver_pays:
            driver += share + (1 if len(names) < remainder else 0)
        for position, pas in enumerate(names):
            person = _person(people, pas)
            person["cents"] += share + (1 if position < remainder else 0)
            person["rides"].append({"date": leg["date"], "direction": leg["direction"]})
    litres = float(d * r / 100)
    return _finish(people, total, driver, {
        "mode": "fuel", "litres": round(litres, 3), "legs": n,
        "distance": str(d), "rate": str(r), "price": str(p), "driver_pays": bool(driver_pays),
    })


def calculate(legs: list[dict], settings: dict, params: dict | None = None) -> dict:
    params = params or {}
    mode = params.get("mode") or settings["mode"]
    if mode == "fuel":
        return calc_fuel(
            legs,
            params.get("distance", settings.get("distance")),
            params.get("rate", settings.get("rate")),
            params.get("price", settings.get("price")),
            bool(params.get("driver_pays", settings.get("driver_pays"))),
        )
    daily = params.get("daily_cost_cents", settings["daily_cost_cents"])
    counts_self = params.get("driver_counts_self", settings["driver_counts_self"])
    return calc_per_day(legs, int(daily), bool(counts_self))
