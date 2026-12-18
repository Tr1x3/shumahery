"""HTTP API для мини-приложения."""
from __future__ import annotations

import html
import json
import logging
import time
from datetime import date

from aiohttp import web

import config
from auth import validate_init_data
from calc import calculate, parse_positive
from db import DB
from fmt import (add_days, direction_label, fmt_date, fmt_day_word, fmt_period, money, parse_date,
                 today, week_start)
from pdf import build_report

log = logging.getLogger("api")


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Notifier:
    """Интерфейс отправки сообщений. Реальная реализация — в bot.py."""

    async def send(self, user_id: int, text: str, button: bool = True) -> bool:  # pragma: no cover
        raise NotImplementedError

    async def send_document(self, user_id: int, data: bytes, filename: str, caption: str) -> bool:  # pragma: no cover
        raise NotImplementedError

    async def send_bill(self, user_id: int, text: str, line_id: int, pay_url: str | None) -> bool:  # pragma: no cover
        raise NotImplementedError

    async def ask_paid_confirm(self, driver_id: int, text: str, line_id: int) -> bool:  # pragma: no cover
        raise NotImplementedError

    async def broadcast(self, user_ids, text: str) -> int:
        sent = 0
        for uid in dict.fromkeys(user_ids):
            if await self.send(uid, text):
                sent += 1
        return sent


# ---------------------------------------------------------------- helpers

def _json(data, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=lambda x: json.dumps(x, ensure_ascii=False))


def _date(value, field: str = "date") -> date:
    try:
        return parse_date(str(value))
    except (TypeError, ValueError):
        raise ApiError(f"Неверная дата: {field}")


def _direction(value) -> str:
    if value not in config.DIRECTIONS:
        raise ApiError("Неверное направление")
    return value


LIVE_HOWTO = ("Чтобы машину было видно, даже когда Telegram свёрнут или закрыт, один раз включи трансляцию "
              "в чате с ботом: 📎 → Геопозиция → «Транслировать геопозицию» → «Пока не выключу».\n"
              "Бот берёт координаты только когда ты «В пути» — после «Выехал» и до «Завершить». "
              "В остальное время они никуда не сохраняются.")

WEEKDAY_NAMES = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]


def _time(value) -> str:
    t = str(value or "").strip()
    try:
        hh, mm = t.split(":")
        assert 0 <= int(hh) < 24 and 0 <= int(mm) < 60
        return f"{int(hh):02d}:{int(mm):02d}"
    except (ValueError, AssertionError):
        raise ApiError("Время в формате ЧЧ:ММ")


def horizon(user: dict) -> int:
    """Сколько дней вперёд показывать (водителю — чтобы видел ранние брони админа)."""
    return config.ADMIN_AHEAD_DAYS if (user["is_admin"] or user["is_driver"]) else config.BOOK_AHEAD_DAYS


def book_horizon(user: dict) -> int:
    """На сколько дней вперёд можно бронировать себе: наперёд — только админ."""
    return config.ADMIN_AHEAD_DAYS if user["is_admin"] else config.BOOK_AHEAD_DAYS


class Service:
    def __init__(self, db: DB, notifier: Notifier):
        self.db = db
        self.n = notifier
        db.sync_admins(config.ADMIN_IDS)

    # ------------------------------------------------------------ auth
    def current_user(self, request: web.Request) -> dict:
        user_id = None
        auth = request.headers.get("Authorization", "")
        if auth.startswith("tma "):
            tg_user = validate_init_data(auth[4:], config.BOT_TOKEN)
            if tg_user:
                user_id = int(tg_user["id"])
                existing = self.db.user(user_id)
                if existing and tg_user.get("username") != existing.get("username"):
                    self.db.run("UPDATE users SET username = ? WHERE id = ?", tg_user.get("username"), user_id)
        elif config.DEV_MODE and request.headers.get("X-Dev-User"):
            user_id = int(request.headers["X-Dev-User"])
        if user_id is None:
            raise ApiError("Открой приложение через Telegram-бота", 401)
        user = self.db.user(user_id)
        if not user or user["status"] != "active":
            raise ApiError("Нет доступа. Напиши боту /start и дождись одобрения админа", 403)
        user["is_admin"] = 1 if user_id in config.ADMIN_IDS else 0
        return user

    # ------------------------------------------------------------ views
    def trip_view(self, trip: dict | None, driver: dict, me: dict, d: date, direction: str) -> dict:
        passengers = self.db.passengers(trip["id"]) if trip else []
        seats = trip["seats"] if trip else driver["seats"]
        slot = None if trip else self.db.week_slot(driver["id"], d.weekday(), direction)
        status = trip["status"] if trip else ("open" if slot["active"] else "cancelled")
        my_booking = next((p["booking_id"] for p in passengers if p["user_id"] == me["id"]), None)
        is_driver = driver["id"] == me["id"]
        return {
            "trip_id": trip["id"] if trip else None,
            "driver_id": driver["id"],
            "driver_name": driver["name"],
            "car": driver.get("car") or "",
            "direction": direction,
            "date": d.isoformat(),
            "time": trip["depart_time"] if trip else slot["time"],
            "status": status,
            "seats": seats,
            "taken": len(passengers),
            "free": max(seats - len(passengers), 0),
            "passengers": [
                {"booking_id": p["booking_id"], "user_id": p["user_id"], "name": p["name"],
                 "guest": p["user_id"] is None, "me": p["user_id"] == me["id"]}
                for p in passengers
            ],
            "my_booking_id": my_booking,
            "is_my_trip": is_driver,
            "can_manage": is_driver or bool(me["is_admin"]),
            "finished": bool(trip and trip.get("finished_at")),
            "tracking": bool(driver["tracking"]),
            "tg_live": self.tg_live(driver["id"]) if is_driver else None,
            # карта видна, пока машина в пути: водителю, админу и тем, кто едет
            "live": bool(trip and driver["tracking"] and status == "departed" and not trip.get("finished_at") and d == today()
                         and (is_driver or me["is_admin"] or my_booking)),
            "price_cents": self.seat_price(driver["id"], d, direction) if status != "cancelled" and passengers else None,
        }

    def seat_price(self, driver_id: int, d: date, direction: str) -> int | None:
        """Сколько стоит одно место в этой поездке (примерно, пока день не закончился)."""
        settings = self.db.ensure_driver_settings(driver_id)
        if settings["mode"] == "per_day":
            day = self.db.all("SELECT id FROM trips WHERE driver_id = ? AND date = ? AND status != 'cancelled'",
                              driver_id, d.isoformat())
            riders = sum(len(self.db.passengers(t["id"])) for t in day)
            if not riders:
                return None
            units = riders + (len(day) if settings["driver_counts_self"] else 0)
            return round(settings["daily_cost_cents"] / units)
        trip = self.db.find_trip(driver_id, d.isoformat(), direction)
        riders = len(self.db.passengers(trip["id"])) if trip else 0
        try:
            res = calculate([{"date": d.isoformat(), "direction": direction,
                              "passengers": [{"key": str(i), "user_id": None, "name": str(i)} for i in range(max(riders, 1))]}],
                            settings)
        except ValueError:
            return None  # пробег/расход/цена ещё не заполнены
        # пробег в настройках — на всю неделю, поэтому делим на типичное число поездок за неделю
        legs_per_week = max(len(config.WORK_DAYS) * len(config.DIRECTIONS), 1)
        return round(res["people"][0]["cents"] / legs_per_week) if riders else None

    def booking_window(self, me: dict, d: date) -> tuple[bool, str]:
        t = today()
        if d.weekday() not in config.WORK_DAYS:
            return False, "В этот день не ездим"
        if d < t:
            return False, "Этот день уже прошёл"
        limit = add_days(t, book_horizon(me))
        if d > limit:
            if config.BOOK_AHEAD_DAYS == 1:
                return False, "Бронь открывается за день до поездки"
            return False, f"Бронь открывается за {config.BOOK_AHEAD_DAYS} дн. до поездки"
        return True, ""

    def schedule(self, me: dict, d: date) -> dict:
        can_book, reason = self.booking_window(me, d)
        directions = []
        for direction, label in config.DIRECTIONS.items():
            trips = [self.trip_view(self.db.find_trip(drv["id"], d.isoformat(), direction), drv, me, d, direction)
                     for drv in self.db.drivers()]
            directions.append({"direction": direction, "label": label, "trips": trips,
                               "my_booking": any(t["my_booking_id"] for t in trips)})
        return {"date": d.isoformat(), "title": fmt_day_word(d), "can_book": can_book,
                "reason": reason, "directions": directions}

    def days(self, me: dict) -> list[dict]:
        t = today()
        back = 7 if (me["is_driver"] or me["is_admin"]) else 0
        out = []
        for i in range(-back, horizon(me) + 1):
            d = add_days(t, i)
            if d.weekday() not in config.WORK_DAYS:
                continue
            out.append({"date": d.isoformat(), "label": fmt_date(d), "offset": i,
                        "bookable": self.booking_window(me, d)[0]})
        return out

    # ------------------------------------------------------------ booking
    def _check_can_manage(self, me: dict, trip_driver_id: int):
        if me["id"] != trip_driver_id and not me["is_admin"]:
            raise ApiError("Это может только водитель этой машины или админ", 403)

    def _driver(self, driver_id) -> dict:
        drv = next((x for x in self.db.drivers() if x["id"] == int(driver_id)), None)
        if not drv:
            raise ApiError("Водитель не найден")
        return drv

    async def book(self, me: dict, body: dict) -> dict:
        drv = self._driver(body.get("driver_id"))
        d = _date(body.get("date"))
        direction = _direction(body.get("direction"))
        target_id = body.get("user_id")
        guest = (body.get("guest_name") or "").strip()[:40]
        for_other = bool(guest) or (target_id is not None and int(target_id) != me["id"])

        if for_other:
            self._check_can_manage(me, drv["id"])
            if d > add_days(today(), config.ADMIN_AHEAD_DAYS):
                raise ApiError("Слишком далеко вперёд")
        else:
            ok, reason = self.booking_window(me, d)
            if not ok and not (me["is_admin"] and d.weekday() in config.WORK_DAYS
                               and d <= add_days(today(), config.ADMIN_AHEAD_DAYS)):
                raise ApiError(reason)
            target_id = me["id"]
            if drv["id"] == me["id"]:
                raise ApiError("Водителю не надо бронировать место в своей машине 🙂")

        trip = self.db.get_or_create_trip(drv["id"], d.isoformat(), direction)
        if trip["status"] == "cancelled":
            raise ApiError("Водитель в этот раз не едет")
        if trip["status"] == "departed" and not for_other and not me["is_admin"]:
            raise ApiError("Машина уже уехала")
        passengers = self.db.passengers(trip["id"])
        if len(passengers) >= trip["seats"]:
            raise ApiError("Мест нет")

        target = None
        if not guest:
            target = self.db.user(int(target_id))
            if not target or target["status"] != "active":
                raise ApiError("Пользователь не найден")
            if target["id"] == drv["id"]:
                raise ApiError("Водитель и так в машине")
            clash = self.db.one(
                "SELECT t.driver_id, u.name FROM bookings b JOIN trips t ON t.id = b.trip_id JOIN users u ON u.id = t.driver_id "
                "WHERE b.user_id = ? AND t.date = ? AND t.direction = ? AND t.status != 'cancelled'",
                target["id"], d.isoformat(), direction)
            if clash:
                who = "Ты уже записан" if target["id"] == me["id"] else f"{target['name']} уже записан(а)"
                raise ApiError(f"{who} к {clash['name']} на это направление")

        self.db.run("INSERT INTO bookings (trip_id, user_id, guest_name, booked_by, created_at) VALUES (?,?,?,?,?)",
                    trip["id"], None if guest else target["id"], guest or None, me["id"], int(time.time()))
        taken = len(passengers) + 1
        where = f"{fmt_day_word(d)}, {direction_label(direction).lower()}"
        if for_other and target:
            await self.n.send(target["id"], f"✅ {me['name']} записал(а) тебя к {drv['name']}: {where}.")
        if drv["id"] != me["id"] and d <= add_days(today(), 1):
            name = guest or target["name"]
            await self.n.send(drv["id"], f"➕ {name} — {where}. Занято {taken}/{trip['seats']}.", button=True)
        return {"ok": True}

    async def unbook(self, me: dict, body: dict) -> dict:
        b = self.db.one("SELECT * FROM bookings WHERE id = ?", int(body.get("booking_id", 0)))
        if not b:
            raise ApiError("Бронь не найдена")
        trip = self.db.trip(b["trip_id"])
        drv = self.db.user(trip["driver_id"])
        own = b["user_id"] == me["id"]
        if not own:
            self._check_can_manage(me, trip["driver_id"])
        elif trip["status"] == "departed" and not me["is_admin"]:
            raise ApiError("Машина уже уехала — попроси водителя убрать тебя")
        self.db.run("DELETE FROM bookings WHERE id = ?", b["id"])
        where = f"{fmt_day_word(trip['date'])}, {direction_label(trip['direction']).lower()}"
        if own:
            if parse_date(trip["date"]) <= add_days(today(), 1):
                await self.n.send(drv["id"], f"➖ {me['name']} отменил(а) бронь: {where}.")
        else:
            if b["user_id"]:
                await self.n.send(b["user_id"], f"❌ {me['name']} убрал(а) тебя из поездки к {drv['name']}: {where}.")
            who = b["guest_name"] or self.db.user(b["user_id"])["name"]
            await self._tell_driver(me, trip, f"убрал(а) из твоей машины: {who}")
        return {"ok": True}

    # ------------------------------------------------------------ driver trip actions
    async def _tell_driver(self, me: dict, trip: dict, what: str) -> None:
        """Админ сделал что-то за водителя — водитель должен об этом знать."""
        if me["id"] != trip["driver_id"]:
            where = f"{fmt_day_word(trip['date'])}, {direction_label(trip['direction']).lower()}"
            await self.n.send(trip["driver_id"], f"🛠 {me['name']} {what} ({where}).")

    def _as_driver(self, me: dict, src) -> dict:
        """За кого действуем: сам водитель — за себя, админ — за любого водителя."""
        driver_id = src.get("driver_id")
        if not driver_id or int(driver_id) == me["id"]:
            if not me["is_driver"]:
                raise ApiError("Только для водителей", 403)
            return me
        self._check_can_manage(me, int(driver_id))
        return self._driver(driver_id)

    def _my_trip(self, me: dict, body: dict) -> dict:
        if body.get("trip_id"):
            trip = self.db.trip(int(body["trip_id"]))
            if not trip:
                raise ApiError("Поездка не найдена")
        else:
            driver_id = int(body.get("driver_id") or me["id"])
            self._driver(driver_id)
            trip = self.db.get_or_create_trip(driver_id, _date(body.get("date")).isoformat(),
                                              _direction(body.get("direction")))
        self._check_can_manage(me, trip["driver_id"])
        return trip

    def _audience(self, trip: dict) -> tuple[list[int], list[int]]:
        booked = [p["user_id"] for p in self.db.passengers(trip["id"]) if p["user_id"]]
        everyone = [u["id"] for u in self.db.active_users()
                    if u["notify"] == "all" and u["id"] != trip["driver_id"] and u["id"] not in booked]
        return booked, everyone

    async def set_time(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        t = _time(body.get("time"))
        if trip["status"] == "departed":
            raise ApiError("Поездка уже началась")
        self.db.run("UPDATE trips SET depart_time = ?, status = 'open' WHERE id = ?", t, trip["id"])
        trip = self.db.trip(trip["id"])
        drv = self.db.user(trip["driver_id"])
        free = trip["seats"] - len(self.db.passengers(trip["id"]))
        where = f"{fmt_day_word(trip['date'])} — {direction_label(trip['direction']).lower()}"
        text = f"🕒 {drv['name']}: {where}, выезд в {t}. Свободно мест: {max(free, 0)} из {trip['seats']}."
        sent = 0
        if body.get("notify", True) and parse_date(trip["date"]) >= today():
            booked, others = self._audience(trip)
            sent += await self.n.broadcast(booked, text + "\nТы в списке 👍")
            sent += await self.n.broadcast(others, text)
        await self._tell_driver(me, trip, f"поставил(а) тебе время выезда {t}")
        return {"ok": True, "notified": sent}

    async def depart(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        if trip["status"] == "departed":
            raise ApiError("Уже отмечено, что машина выехала")
        if trip["status"] == "cancelled":
            raise ApiError("Поездка отменена")
        res = await self.mark_departed(trip)
        if trip["driver_id"] == me["id"] and self.tracking(me["id"]) and not self.tg_live(me["id"]):
            await self.n.send(me["id"], "📍 " + LIVE_HOWTO, button=False)
        await self._tell_driver(me, trip, "отметил(а), что ты выехал")
        return res

    async def mark_departed(self, trip: dict, notify: bool = True) -> dict:
        # прошлая незавершённая поездка этого водителя закрывается сама
        for old in self.db.all("SELECT id FROM trips WHERE driver_id = ? AND status = 'departed' AND finished_at IS NULL "
                               "AND id != ?", trip["driver_id"], trip["id"]):
            self._finish_row(old["id"])
        self.db.run("UPDATE trips SET status = 'departed', departed_at = ?, finished_at = NULL WHERE id = ?",
                    int(time.time()), trip["id"])
        self.db.run("DELETE FROM trip_location WHERE trip_id = ?", trip["id"])
        drv = self.db.user(trip["driver_id"])
        sent = 0
        if notify:
            label = direction_label(trip["direction"]).lower()
            booked, others = self._audience(trip)
            sent += await self.n.broadcast(booked, f"🚗 {drv['name']} выехал(а) {label}! Ты в списке — выходи 🏃")
            sent += await self.n.broadcast(others, f"🚗 {drv['name']} выехал(а) {label}.")
        return {"ok": True, "notified": sent, "trip_id": trip["id"]}

    def _finish_row(self, trip_id: int) -> None:
        self.db.run("UPDATE trips SET finished_at = ? WHERE id = ?", int(time.time()), trip_id)
        self.db.run("DELETE FROM trip_location WHERE trip_id = ?", trip_id)  # координаты больше не храним

    async def finish(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        if trip["status"] != "departed":
            raise ApiError("Сначала отметь «Выехал»")
        if trip["finished_at"]:
            raise ApiError("Поездка уже завершена")
        res = await self.finish_trip(trip)
        await self._tell_driver(me, trip, "завершил(а) твою поездку")
        return res

    async def finish_trip(self, trip: dict) -> dict:
        self._finish_row(trip["id"])
        drv = self.db.user(trip["driver_id"])
        booked, _ = self._audience(trip)
        price = self.seat_price(trip["driver_id"], parse_date(trip["date"]), trip["direction"])
        extra = f" Примерно {money(price)} за место — точный счёт в конце недели." if price else ""
        sent = await self.n.broadcast(booked, f"🏁 {drv['name']}: приехали ({direction_label(trip['direction']).lower()}).{extra}")
        return {"ok": True, "notified": sent}

    # ------------------------------------------------------------ live location
    def note_live(self, driver_id: int, live_until: int) -> None:
        """Запоминаем только факт трансляции (без координат)."""
        self.db.run("INSERT INTO driver_live (user_id, live_until, seen_at) VALUES (?,?,?) ON CONFLICT (user_id) "
                    "DO UPDATE SET live_until = excluded.live_until, seen_at = excluded.seen_at",
                    driver_id, live_until, int(time.time()))

    def tracking(self, driver_id: int) -> bool:
        return bool(self.db.ensure_driver_settings(driver_id)["tracking"])

    def tg_live(self, driver_id: int) -> bool:
        row = self.db.one("SELECT live_until FROM driver_live WHERE user_id = ?", driver_id)
        return bool(row and row["live_until"] > time.time())

    def save_location(self, driver_id: int, lat, lon, accuracy=None, heading=None, trip_id=None) -> dict:
        try:
            lat, lon = float(lat), float(lon)
            assert -90 <= lat <= 90 and -180 <= lon <= 180
        except (TypeError, ValueError, AssertionError):
            raise ApiError("Неверные координаты")
        if not self.tracking(driver_id):
            raise ApiError("Отслеживание для этого водителя выключено", 409)
        sql = ("SELECT * FROM trips WHERE driver_id = ? AND status = 'departed' AND finished_at IS NULL AND date = ?"
               + (" AND id = ?" if trip_id else "") + " ORDER BY departed_at DESC LIMIT 1")
        args = [driver_id, today().isoformat()] + ([int(trip_id)] if trip_id else [])
        trip = self.db.one(sql, *args)
        if not trip:
            raise ApiError("Геолокация передаётся только во время поездки", 409)
        num = lambda v: float(v) if isinstance(v, (int, float)) else None  # noqa: E731
        self.db.run("INSERT INTO trip_location (trip_id, lat, lon, accuracy, heading, updated_at) VALUES (?,?,?,?,?,?) "
                    "ON CONFLICT (trip_id) DO UPDATE SET lat = excluded.lat, lon = excluded.lon, "
                    "accuracy = excluded.accuracy, heading = excluded.heading, updated_at = excluded.updated_at",
                    trip["id"], lat, lon, num(accuracy), num(heading), int(time.time()))
        return {"ok": True, "trip_id": trip["id"]}

    def post_location(self, me: dict, body: dict) -> dict:
        return self.save_location(me["id"], body.get("lat"), body.get("lon"), body.get("accuracy"),
                                  body.get("heading"), body.get("trip_id"))

    def get_location(self, me: dict, trip_id) -> dict:
        trip = self.db.trip(int(trip_id or 0))
        if not trip:
            raise ApiError("Поездка не найдена", 404)
        booked = any(p["user_id"] == me["id"] for p in self.db.passengers(trip["id"]))
        if me["id"] != trip["driver_id"] and not me["is_admin"] and not booked:
            raise ApiError("Машину видят только те, кто в ней едет", 403)
        live = trip["status"] == "departed" and not trip["finished_at"] and self.tracking(trip["driver_id"])
        loc = self.db.one("SELECT lat, lon, accuracy, heading, updated_at FROM trip_location WHERE trip_id = ?", trip["id"])
        if loc:
            loc["age"] = max(int(time.time()) - loc["updated_at"], 0)
        return {"live": live, "finished": bool(trip["finished_at"]), "location": loc if live else None}

    async def cancel(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        if trip["status"] == "departed" and parse_date(trip["date"]) >= today():
            raise ApiError("Поездка уже началась")
        self.db.run("UPDATE trips SET status = 'cancelled' WHERE id = ?", trip["id"])
        drv = self.db.user(trip["driver_id"])
        reason = (body.get("reason") or "").strip()[:200]
        if parse_date(trip["date"]) >= today():
            booked, _ = self._audience(trip)
            text = (f"⛔ {drv['name']} не едет {fmt_day_word(trip['date'])} "
                    f"({direction_label(trip['direction']).lower()}).") + (f"\n{reason}" if reason else "")
            await self.n.broadcast(booked, text + "\nТвоя бронь на эту поездку не действует — посмотри другие варианты.")
        await self._tell_driver(me, trip, "отметил(а), что ты не едешь")
        return {"ok": True}

    async def reopen(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        self.db.run("UPDATE trips SET status = 'open', departed_at = NULL, finished_at = NULL WHERE id = ?", trip["id"])
        self.db.run("DELETE FROM trip_location WHERE trip_id = ?", trip["id"])
        await self._tell_driver(me, trip, "снял(а) отметку «выехал»" if trip["status"] == "departed" else "вернул(а) твою поездку")
        return {"ok": True}

    async def confirm(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        if parse_date(trip["date"]) >= today():
            raise ApiError("Это для прошедших поездок")
        if body.get("happened"):  # сразу завершённая: ту, что сейчас в пути, не трогаем
            now = int(time.time())
            self.db.run("UPDATE trips SET status = 'departed', departed_at = ?, finished_at = ? WHERE id = ?",
                        now, now, trip["id"])
        else:
            self.db.run("UPDATE trips SET status = 'cancelled' WHERE id = ?", trip["id"])
        await self._tell_driver(me, trip, "отметил(а): поездка " + ("была" if body.get("happened") else "не состоялась"))
        return {"ok": True}

    async def set_seats(self, me: dict, body: dict) -> dict:
        trip = self._my_trip(me, body)
        seats = int(body.get("seats", 0))
        taken = len(self.db.passengers(trip["id"]))
        if not 1 <= seats <= 8:
            raise ApiError("Мест от 1 до 8")
        if seats < taken:
            raise ApiError(f"Уже записано {taken} — сначала убери кого-нибудь")
        self.db.run("UPDATE trips SET seats = ? WHERE id = ?", seats, trip["id"])
        return {"ok": True}

    # ------------------------------------------------------------ rides & money
    def legs(self, driver_id: int, a: str, b: str) -> list[dict]:
        trips = self.db.all("SELECT * FROM trips WHERE driver_id = ? AND date BETWEEN ? AND ? AND status = 'departed' "
                            "ORDER BY date, CASE direction WHEN 'to' THEN 0 ELSE 1 END", driver_id, a, b)
        out = []
        for t in trips:
            pas = [{"key": f"u{p['user_id']}" if p["user_id"] else "g:" + p["name"].strip().lower(),
                    "user_id": p["user_id"], "name": p["name"]} for p in self.db.passengers(t["id"])]
            out.append({"date": t["date"], "direction": t["direction"], "passengers": pas, "trip_id": t["id"]})
        return out

    def unconfirmed(self, driver_id: int, a: str | None = None, b: str | None = None) -> list[dict]:
        end = min(b, add_days(today(), -1).isoformat()) if b else add_days(today(), -1).isoformat()
        rows = self.db.all("SELECT * FROM trips WHERE driver_id = ? AND status = 'open' AND date <= ? AND date >= ? "
                           "ORDER BY date, CASE direction WHEN 'to' THEN 0 ELSE 1 END", driver_id, end, a or "0000")
        out = []
        for t in rows:
            pas = self.db.passengers(t["id"])
            if not pas and not t["depart_time"]:
                continue  # пустая заготовка — никто не записывался, не о чем спрашивать
            out.append({"trip_id": t["id"], "date": t["date"], "label": fmt_date(t["date"]),
                        "direction": t["direction"], "time": t["depart_time"],
                        "passengers": [p["name"] for p in pas]})
        return out

    def cabinet(self, me: dict, a: str, b: str) -> dict:
        rows = self.db.all(
            "SELECT t.*, u.name AS driver_name FROM bookings bk JOIN trips t ON t.id = bk.trip_id "
            "JOIN users u ON u.id = t.driver_id WHERE bk.user_id = ? AND t.date BETWEEN ? AND ? "
            "ORDER BY t.date, CASE t.direction WHEN 'to' THEN 0 ELSE 1 END", me["id"], a, b)
        by_driver: dict[int, dict] = {}
        for t in rows:
            g = by_driver.setdefault(t["driver_id"], {"driver_id": t["driver_id"], "driver_name": t["driver_name"],
                                                      "rides": [], "count": 0, "estimate_cents": None})
            g["rides"].append({"date": t["date"], "label": fmt_date(t["date"]), "direction": t["direction"],
                               "time": t["depart_time"], "status": t["status"]})
            if t["status"] == "departed":
                g["count"] += 1
        for g in by_driver.values():
            settings = self.db.ensure_driver_settings(g["driver_id"])
            g["mode"] = settings["mode"]
            try:
                res = calculate(self.legs(g["driver_id"], a, b), settings)
                mine = next((p for p in res["people"] if p["user_id"] == me["id"]), None)
                g["estimate_cents"] = mine["cents"] if mine else 0
            except ValueError:
                g["estimate_cents"] = None  # у «топливного» водителя ещё нет цифр пробега/цены
        bills = self.db.all(
            "SELECT l.id, l.rides, l.cents, l.paid, l.claimed_at, s.date_from, s.date_to, s.created_at, s.driver_id, u.name AS driver_name "
            "FROM settlement_lines l JOIN settlements s ON s.id = l.settlement_id JOIN users u ON u.id = s.driver_id "
            "WHERE l.user_id = ? ORDER BY s.created_at DESC LIMIT 30", me["id"])
        for bill in bills:
            bill["period"] = fmt_period(bill["date_from"], bill["date_to"])
            pay = self.db.ensure_driver_settings(bill["driver_id"])
            bill["pay_how"], bill["pay_number"] = pay["pay_how"], pay["pay_number"]
            bill["pay_url"] = pay_link(pay, bill["cents"])
            bill["amount"] = amount_plain(bill["cents"]).replace(".", ",")
        out = {"from": a, "to": b, "drivers": list(by_driver.values()), "bills": bills,
               "total_rides": sum(g["count"] for g in by_driver.values())}
        if me["is_driver"]:
            out["my_car"] = self.my_car(me, a, b)
        return out

    def payments(self, driver_id: int) -> dict | None:
        """Кто оплатил последний счёт водителя, а кто нет; плюс долги с прошлых недель."""
        last = self.db.one("SELECT * FROM settlements WHERE driver_id = ? ORDER BY created_at DESC LIMIT 1", driver_id)
        if not last:
            return None
        q = ("SELECT l.id, l.user_id, l.name, l.cents, l.paid, l.claimed_at, s.date_from, s.date_to FROM settlement_lines l "
             "JOIN settlements s ON s.id = l.settlement_id WHERE ")
        lines = self.db.all(q + "l.settlement_id = ? AND l.cents > 0 ORDER BY l.paid, l.claimed_at IS NULL, l.name", last["id"])
        older = self.db.all(q + "s.driver_id = ? AND s.id != ? AND l.paid = 0 AND l.cents > 0 "
                                "ORDER BY s.date_from, l.name", driver_id, last["id"])
        return {"period": fmt_period(last["date_from"], last["date_to"]), "from": last["date_from"], "to": last["date_to"],
                "lines": lines, "older": older,
                "paid": sum(1 for x in lines if x["paid"]), "claimed": sum(1 for x in lines if not x["paid"] and x["claimed_at"])}

    def my_car(self, me: dict, a: str, b: str) -> dict:
        """Для водителя: его поездки за период, кто сколько должен и его собственная доля."""
        trips = self.db.all("SELECT * FROM trips WHERE driver_id = ? AND date BETWEEN ? AND ? AND status != 'cancelled' "
                            "ORDER BY date, CASE direction WHEN 'to' THEN 0 ELSE 1 END", me["id"], a, b)
        rows = []
        for t in trips:
            pas = self.db.passengers(t["id"])
            if t["status"] == "open" and not pas and not t["depart_time"]:
                continue
            rows.append({"trip_id": t["id"], "date": t["date"], "direction": t["direction"], "time": t["depart_time"],
                         "status": t["status"], "finished": bool(t["finished_at"]),
                         "passengers": [p["name"] for p in pas],
                         "price_cents": self.seat_price(me["id"], parse_date(t["date"]), t["direction"])})
        settings = self.db.ensure_driver_settings(me["id"])
        res, error = None, None
        legs = self.legs(me["id"], a, b)
        if legs:
            try:
                calc = calculate(legs, settings)
                res = {"total_cents": calc["total_cents"], "driver_cents": calc["driver_cents"], "mode": calc["mode"],
                       "people": [{"name": p["name"], "user_id": p["user_id"], "rides": p["ride_count"],
                                   "cents": p["cents"]} for p in calc["people"]]}
            except ValueError:
                error = "Заполни пробег, расход и цену литра во вкладке «Расчёт», чтобы видеть суммы"
        return {"trips": rows, "done": sum(1 for t in rows if t["status"] == "departed"), "result": res,
                "payments": self.payments(me["id"]),
                "error": error, "counts_self": bool(settings["driver_counts_self"]) if settings["mode"] == "per_day"
                else bool(settings["driver_pays"])}

    def driver_overview(self, me: dict, src) -> dict:
        me = self._as_driver(me, src)
        settings = self.db.ensure_driver_settings(me["id"])
        last = self.db.one("SELECT date_to FROM settlements WHERE driver_id = ? ORDER BY date_to DESC LIMIT 1", me["id"])
        t = today()
        ws = week_start(t)
        presets = [
            {"id": "this_week", "label": "Эта неделя", "from": ws.isoformat(), "to": add_days(ws, 6).isoformat()},
            {"id": "last_week", "label": "Прошлая неделя", "from": add_days(ws, -7).isoformat(),
             "to": add_days(ws, -1).isoformat()},
        ]
        if last:
            presets.insert(0, {"id": "since_last", "label": "С прошлого расчёта",
                               "from": add_days(parse_date(last["date_to"]), 1).isoformat(), "to": t.isoformat()})
        settlements = self.db.all("SELECT * FROM settlements WHERE driver_id = ? ORDER BY created_at DESC LIMIT 12",
                                  me["id"])
        for s in settlements:
            s["period"] = fmt_period(s["date_from"], s["date_to"])
            s["lines"] = self.db.all("SELECT id, user_id, name, rides, cents, paid, claimed_at FROM settlement_lines "
                                     "WHERE settlement_id = ? ORDER BY name", s["id"])
            s.pop("params", None)
        return {"settings": settings, "unconfirmed": self.unconfirmed(me["id"]), "presets": presets,
                "settlements": settlements}

    def week(self, me: dict, src) -> dict:
        """Обычная неделя водителя: по каждому рабочему дню и направлению — едет ли и во сколько."""
        me = self._as_driver(me, src)
        days = []
        for wd in config.WORK_DAYS:
            slots = {}
            for direction in config.DIRECTIONS:
                s = self.db.week_slot(me["id"], wd, direction)
                slots[direction] = {"active": bool(s["active"]), "time": s["time"]}
            days.append({"weekday": wd, "label": WEEKDAY_NAMES[wd], "slots": slots})
        return {"days": days, "directions": config.DIRECTIONS}

    def save_week(self, me: dict, body: dict) -> dict:
        """Меняет обычную неделю. Будущие поездки, куда ещё никто не записан, подстраиваются сразу."""
        me = self._as_driver(me, body)
        wd = int(body.get("weekday", -1))
        if wd not in config.WORK_DAYS:
            raise ApiError("В этот день не ездим")
        direction = _direction(body.get("direction"))
        active = 1 if body.get("active", True) else 0
        t = _time(body["time"]) if body.get("time") else None
        self.db.run("INSERT INTO driver_week (user_id, weekday, direction, active, time) VALUES (?,?,?,?,?) "
                    "ON CONFLICT (user_id, weekday, direction) DO UPDATE SET active = excluded.active, time = excluded.time",
                    me["id"], wd, direction, active, t)
        kept = 0
        for trip in self.db.all("SELECT * FROM trips WHERE driver_id = ? AND direction = ? AND date >= ? AND status != 'departed'",
                                me["id"], direction, today().isoformat()):
            if parse_date(trip["date"]).weekday() != wd:
                continue
            if self.db.passengers(trip["id"]):
                kept += 1  # там уже люди — меняет сам водитель кнопками в поездке, с рассылкой
                continue
            self.db.run("UPDATE trips SET depart_time = ?, status = ? WHERE id = ?",
                        t, "open" if active else "cancelled", trip["id"])
        return {"ok": True, "kept": kept, **self.week(me, {})}

    def save_settings(self, me: dict, body: dict) -> dict:
        me = self._as_driver(me, body)
        s = self.db.ensure_driver_settings(me["id"])
        if "mode" in body:
            if body["mode"] not in ("per_day", "fuel"):
                raise ApiError("Неверный способ расчёта")
            s["mode"] = body["mode"]
        if "seats" in body:
            s["seats"] = max(1, min(8, int(body["seats"])))
        if "car" in body:
            s["car"] = str(body["car"])[:40]
        if "daily_cost" in body:
            v = parse_positive(body["daily_cost"], 10000)
            if v is None:
                raise ApiError("Цена дня — число больше нуля")
            s["daily_cost_cents"] = int(v * 100)
        for flag in ("driver_counts_self", "driver_pays"):
            if flag in body:
                s[flag] = 1 if body[flag] else 0
        for f in ("distance", "rate", "price"):
            if f in body:
                s[f] = str(body[f]).strip()[:12]
        if "pay_how" in body:
            s["pay_how"] = str(body["pay_how"]).strip()[:200]
        if "pay_number" in body:
            s["pay_number"] = str(body["pay_number"]).strip()[:40]
        if "pay_url" in body:
            url = str(body["pay_url"]).strip()[:500]
            if url and not url.startswith("https://"):
                raise ApiError("Ссылка на оплату должна начинаться с https://")
            s["pay_url"] = url
        self.db.run("UPDATE driver_settings SET car=?, seats=?, mode=?, daily_cost_cents=?, driver_counts_self=?, "
                    "distance=?, rate=?, price=?, driver_pays=?, pay_how=?, pay_number=?, pay_url=? WHERE user_id=?",
                    s["car"], s["seats"], s["mode"], s["daily_cost_cents"], s["driver_counts_self"],
                    s["distance"], s["rate"], s["price"], s["driver_pays"], s["pay_how"], s["pay_number"],
                    s["pay_url"], me["id"])
        return {"ok": True, "settings": s}

    def _calc(self, me: dict, body: dict) -> tuple[dict, list[dict], str, str, dict]:
        if not me["is_driver"]:
            raise ApiError("Только для водителей", 403)
        a, b = _date(body.get("from"), "from"), _date(body.get("to"), "to")
        if a > b:
            raise ApiError("Начало периода позже конца")
        params = body.get("params") or {}
        if "daily_cost" in params:
            v = parse_positive(params.pop("daily_cost"), 10000)
            if v is None:
                raise ApiError("Цена дня — число больше нуля")
            params["daily_cost_cents"] = int(v * 100)
        settings = self.db.ensure_driver_settings(me["id"])
        legs = self.legs(me["id"], a.isoformat(), b.isoformat())
        if not legs:
            raise ApiError("За этот период нет состоявшихся поездок")
        try:
            result = calculate(legs, settings, params)
        except ValueError as e:
            raise ApiError(str(e))
        return result, legs, a.isoformat(), b.isoformat(), params

    def _remember(self, me: dict, params: dict) -> None:
        """Запоминаем цифры расчёта: они нужны для сумм в кабинете и подставятся в следующий раз."""
        save = {k: params[k] for k in ("distance", "rate", "price", "driver_pays", "driver_counts_self") if k in params}
        if "daily_cost_cents" in params:
            save["daily_cost"] = str(params["daily_cost_cents"] / 100)
        if save:
            self.save_settings(me, save)

    def calc_preview(self, me: dict, body: dict) -> dict:
        me = self._as_driver(me, body)
        result, legs, a, b, params = self._calc(me, body)
        self._remember(me, params)
        result["unconfirmed"] = len(self.unconfirmed(me["id"], a, b))
        overlap = self.db.all("SELECT date_from, date_to FROM settlements WHERE driver_id = ? AND date_from <= ? "
                              "AND date_to >= ? ORDER BY date_from", me["id"], b, a)
        result["overlap"] = [fmt_period(o["date_from"], o["date_to"]) for o in overlap]
        result["period"] = fmt_period(a, b)
        for p in result["people"]:
            p["money"] = money(p["cents"])
        return result

    def _pdf(self, me: dict, result: dict, legs: list[dict], a: str, b: str) -> bytes:
        return build_report(me["name"], a, b, result, legs)

    async def calc_pdf(self, me: dict, body: dict) -> dict:
        drv = self._as_driver(me, body)
        result, legs, a, b, _ = self._calc(drv, body)
        data = self._pdf(drv, result, legs, a, b)
        ok = await self.n.send_document(me["id"], data, f"poezdki_{a}_{b}.pdf",
                                        f"📄 Поездки за {fmt_period(a, b)}")
        return {"ok": ok}

    async def calc_send(self, me: dict, body: dict) -> dict:
        sender, me = me, self._as_driver(me, body)
        result, legs, a, b, params = self._calc(me, body)
        self._remember(me, params)
        sid = self.db.run("INSERT INTO settlements (driver_id, date_from, date_to, mode, params, total_cents, driver_cents, "
                          "created_at) VALUES (?,?,?,?,?,?,?,?)", me["id"], a, b, result["mode"],
                          json.dumps(params, ensure_ascii=False), result["total_cents"], result["driver_cents"],
                          int(time.time()))
        pay = self.db.ensure_driver_settings(me["id"])
        sent = 0
        for p in result["people"]:
            line_id = self.db.run("INSERT INTO settlement_lines (settlement_id, user_id, name, rides, cents, details) "
                                  "VALUES (?,?,?,?,?,?)", sid, p["user_id"], p["name"], p["ride_count"], p["cents"],
                                  json.dumps(p["rides"], ensure_ascii=False))
            if p["user_id"] and p["cents"] > 0:
                if await self.n.send_bill(p["user_id"], bill_text(me["name"], a, b, p, result, pay), line_id,
                                          pay_link(pay, p["cents"])):
                    sent += 1
        data = self._pdf(me, result, legs, a, b)
        for uid in dict.fromkeys((me["id"], sender["id"])):
            await self.n.send_document(uid, data, f"poezdki_{a}_{b}.pdf",
                                       f"📄 {me['name']}: расчёт за {fmt_period(a, b)}. Счета отправлены: {sent}.")
        return {"ok": True, "sent": sent, "settlement_id": sid}

    def bill_line(self, line_id: int) -> dict | None:
        return self.db.one("SELECT l.*, s.driver_id, s.date_from, s.date_to FROM settlement_lines l "
                           "JOIN settlements s ON s.id = l.settlement_id WHERE l.id = ?", line_id)

    async def set_paid(self, me: dict, body: dict) -> dict:
        line = self.bill_line(int(body.get("line_id", 0)))
        if not line:
            raise ApiError("Строка не найдена")
        self._check_can_manage(me, line["driver_id"])
        await self.confirm_paid(line, bool(body.get("paid")), by_admin=me["id"] != line["driver_id"])
        return {"ok": True}

    async def confirm_paid(self, line: dict, ok: bool, by_admin: bool = False) -> None:
        """Водитель подтвердил оплату (или сказал, что денег нет) — из приложения или из бота."""
        was_claimed = bool(line.get("claimed_at"))
        if ok:
            self.db.run("UPDATE settlement_lines SET paid = 1 WHERE id = ?", line["id"])
        else:
            self.db.run("UPDATE settlement_lines SET paid = 0, claimed_at = NULL WHERE id = ?", line["id"])
        changed = (ok and not line["paid"]) or (not ok and (line["paid"] or was_claimed))
        if not line["user_id"] or not changed:
            return  # ничего не поменялось — не беспокоим человека
        if by_admin:
            period = fmt_period(line["date_from"], line["date_to"])
            await self.n.send(line["user_id"], f"✅ Оплата {money(line['cents'])} за {period} отмечена." if ok else
                              f"⚠️ Отметка об оплате {money(line['cents'])} за {period} снята.", button=not ok)
            return
        drv = self.db.user(line["driver_id"])
        await self.n.send(line["user_id"],
                          f"✅ {drv['name']} подтвердил(а) оплату {money(line['cents'])}." if ok else
                          f"⚠️ {drv['name']} пока не видит оплату {money(line['cents'])} "
                          f"за {fmt_period(line['date_from'], line['date_to'])}. Проверь перевод.", button=not ok)

    async def claim_paid(self, me: dict, body: dict) -> dict:
        line = self.bill_line(int(body.get("line_id", 0)))
        if not line or line["user_id"] != me["id"]:
            raise ApiError("Счёт не найден")
        if line["paid"]:
            return {"ok": True, "already": True}
        # без подтверждений: нажал «Я оплатил» — значит оплачено, водитель просто видит это
        self.db.run("UPDATE settlement_lines SET paid = 1, claimed_at = ? WHERE id = ?", int(time.time()), line["id"])
        await self.n.send(line["driver_id"], f"💸 {me['name']} оплатил(а) {money(line['cents'])} "
                                             f"за {fmt_period(line['date_from'], line['date_to'])}.", button=False)
        return {"ok": True}

    # ------------------------------------------------------------ admin
    def _admin(self, me: dict):
        if not me["is_admin"]:
            raise ApiError("Только для админа", 403)

    def admin_users(self, me: dict) -> dict:
        self._admin(me)
        return {"users": self.db.all("SELECT id, name, username, status, is_admin, is_driver, created_at, "
                                     "COALESCE(d.tracking, 1) AS tracking FROM users "
                                     "LEFT JOIN driver_settings d ON d.user_id = users.id "
                                     "ORDER BY status = 'pending' DESC, name")}

    async def admin_update(self, me: dict, body: dict) -> dict:
        self._admin(me)
        uid = int(body.get("id", 0))
        user = self.db.user(uid)
        if not user:
            raise ApiError("Пользователь не найден")
        if "is_admin" in body:
            raise ApiError("Права админа задаются только в настройках сервера")
        if uid in config.ADMIN_IDS and body.get("status") in ("blocked", "pending"):
            raise ApiError("Админу доступ не закрывается")
        if "name" in body:
            name = str(body["name"]).strip()[:40]
            if name:
                self.db.run("UPDATE users SET name = ? WHERE id = ?", name, uid)
        if "is_driver" in body:
            self.db.run("UPDATE users SET is_driver = ? WHERE id = ?", 1 if body["is_driver"] else 0, uid)
            if body["is_driver"]:
                self.db.ensure_driver_settings(uid)
        if "tracking" in body and self.db.user(uid)["is_driver"]:
            self.db.set_tracking(uid, bool(body["tracking"]))
        if body.get("status") in ("active", "blocked", "pending"):
            self.db.run("UPDATE users SET status = ? WHERE id = ?", body["status"], uid)
            if body["status"] == "active" and user["status"] != "active":
                await self.n.send(uid, "🎉 Доступ открыт! Жми кнопку ниже, чтобы бронировать место в машине.")
        return {"ok": True, "user": self.db.user(uid)}

    def me(self, me: dict) -> dict:
        return {
            "user": me,
            "today": today().isoformat(),
            "directions": config.DIRECTIONS,
            "currency": config.CURRENCY,
            "book_ahead": config.BOOK_AHEAD_DAYS,
            "admin_ahead": config.ADMIN_AHEAD_DAYS,
            "drivers": [{"id": d["id"], "name": d["name"], "car": d["car"]} for d in self.db.drivers()],
            "users": [{"id": u["id"], "name": u["name"]} for u in self.db.active_users()]
            if (me["is_driver"] or me["is_admin"]) else [],
            "week": {"from": week_start(today()).isoformat(), "to": add_days(week_start(today()), 6).isoformat()},
        }

    def save_me(self, me: dict, body: dict) -> dict:
        if body.get("notify") in ("all", "mine"):
            self.db.run("UPDATE users SET notify = ? WHERE id = ?", body["notify"], me["id"])
        if "name" in body and str(body["name"]).strip():
            self.db.run("UPDATE users SET name = ? WHERE id = ?", str(body["name"]).strip()[:40], me["id"])
        return {"ok": True, "user": self.db.user(me["id"])}


def amount_plain(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def pay_link(pay: dict, cents: int) -> str | None:
    url = (pay or {}).get("pay_url") or ""
    if not url:
        return None
    a = amount_plain(cents)
    return url.replace("{amount}", a).replace("{amount_comma}", a.replace(".", ","))


def pay_block(pay: dict, cents: int) -> list[str]:
    """Реквизиты в HTML: номер и сумма в <code> — в Telegram копируются одним нажатием."""
    if not pay or not (pay.get("pay_how") or pay.get("pay_number")):
        return []
    out = ["", "💳 <b>Как оплатить</b>"]
    if pay.get("pay_how"):
        out.append(html.escape(pay["pay_how"]))
    if pay.get("pay_number"):
        out.append(f"Номер: <code>{html.escape(pay['pay_number'])}</code>")
    out.append(f"Сумма: <code>{amount_plain(cents).replace('.', ',')}</code>")
    out.append("<i>Нажми на номер или сумму — скопируется.</i>")
    return out


def bill_text(driver_name: str, a: str, b: str, person: dict, result: dict, pay: dict | None = None) -> str:
    lines = [f"🧾 <b>Счёт от {html.escape(driver_name)}</b> за {fmt_period(a, b)}",
             f"Поездок: {person['ride_count']}",
             f"К оплате: <b>{money(person['cents'])}</b>"]
    lines += pay_block(pay, person["cents"])
    lines.append("")
    days: dict[str, list[str]] = {}
    for r in person["rides"]:
        days.setdefault(r["date"], []).append(direction_label(r["direction"]).lower())
    for d, dirs in days.items():
        lines.append(f"• {fmt_date(d)}: {', '.join(dirs)}")
    if result["mode"] == "per_day":
        lines.append(f"\nДень стоит {money(result['daily_cost_cents'])}, делится на все поездки дня.")
    else:
        lines.append(f"\nТопливо: {result['distance']} км × {result['rate']} л/100 × {result['price']} = "
                     f"{money(result['total_cents'])}, поровну на {result['legs']} поездок.")
    return "\n".join(lines)


# ---------------------------------------------------------------- aiohttp app

def create_app(db: DB, notifier: Notifier, svc: Service | None = None) -> web.Application:
    svc = svc or Service(db, notifier)

    @web.middleware
    async def middleware(request: web.Request, handler):
        if request.method == "OPTIONS":
            resp = web.Response()
        else:
            try:
                resp = await handler(request)
            except ApiError as e:
                resp = _json({"error": str(e)}, e.status)
            except web.HTTPException:
                raise
            except Exception:  # noqa: BLE001
                log.exception("API error")
                resp = _json({"error": "Ошибка на сервере"}, 500)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-Dev-User"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return resp

    app = web.Application(middlewares=[middleware])

    async def body(request) -> dict:
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            return {}
        return data if isinstance(data, dict) else {}

    def get(path, fn):
        async def handler(request):
            me = svc.current_user(request)
            return _json(fn(me, request.query))
        app.router.add_get(path, handler)

    def post(path, fn, is_async=False):
        async def handler(request):
            me = svc.current_user(request)
            data = await body(request)
            res = await fn(me, data) if is_async else fn(me, data)
            return _json(res)
        app.router.add_post(path, handler)

    async def health(_):
        return _json({"ok": True})

    async def options(_):
        return web.Response()

    app.router.add_get("/api/health", health)
    app.router.add_route("OPTIONS", "/api/{tail:.*}", options)
    get("/api/me", lambda me, q: svc.me(me))
    get("/api/days", lambda me, q: {"days": svc.days(me)})
    get("/api/schedule", lambda me, q: svc.schedule(me, _date(q.get("date") or today().isoformat())))
    get("/api/cabinet", lambda me, q: svc.cabinet(me, q.get("from") or week_start(today()).isoformat(),
                                                   q.get("to") or add_days(week_start(today()), 6).isoformat()))
    get("/api/driver", lambda me, q: svc.driver_overview(me, q))
    get("/api/admin/users", lambda me, q: svc.admin_users(me))
    get("/api/driver/week", lambda me, q: svc.week(me, q))
    post("/api/driver/week", svc.save_week)
    post("/api/me", svc.save_me)
    post("/api/book", svc.book, True)
    post("/api/unbook", svc.unbook, True)
    post("/api/trip/time", svc.set_time, True)
    post("/api/trip/depart", svc.depart, True)
    post("/api/trip/finish", svc.finish, True)
    post("/api/trip/location", svc.post_location)
    get("/api/trip/location", lambda me, q: svc.get_location(me, q.get("trip_id")))
    post("/api/trip/cancel", svc.cancel, True)
    post("/api/trip/reopen", svc.reopen, True)
    post("/api/trip/confirm", svc.confirm, True)
    post("/api/trip/seats", svc.set_seats, True)
    post("/api/driver/settings", svc.save_settings)
    post("/api/driver/calc", svc.calc_preview)
    post("/api/driver/pdf", svc.calc_pdf, True)
    post("/api/driver/send", svc.calc_send, True)
    post("/api/driver/paid", svc.set_paid, True)
    post("/api/bill/claim", svc.claim_paid, True)
    post("/api/admin/user", svc.admin_update, True)
    return app
