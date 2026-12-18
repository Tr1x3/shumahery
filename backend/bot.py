"""Telegram-бот: доступ, рассылки, кнопка «Выехал» для водителей."""
from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, MenuButtonWebApp, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove,
                           WebAppInfo)

import config
from api import LIVE_HOWTO, ApiError, Notifier, Service
from auth import display_name
from db import DB
from fmt import add_days, direction_label, fmt_day_word, money, now, today

log = logging.getLogger("bot")

BTN_DEPART = "🚗 Выехал"
BTN_WHO = "📋 Кто едет"
BTN_FINISH = "🏁 Приехали"
FOREVER = 0x7FFFFFFF  # «Пока не выключу» в Telegram
SPLIT_HOUR = 13  # до 13:00 «Выехал» = в колледж, после — обратно


class AppLink:
    """Текущий адрес мини-приложения (меняется, если меняется адрес туннеля)."""

    def __init__(self):
        self.api_url = config.PUBLIC_URL

    @property
    def url(self) -> str:
        base = config.WEBAPP_URL if config.WEBAPP_URL != "/" else f"{self.api_url}/app/"
        return f"{base}?api={quote(self.api_url, safe='')}" if self.api_url else base


class BotNotifier(Notifier):
    def __init__(self, bot: Bot, link: AppLink):
        self.bot = bot
        self.link = link

    def app_button(self, text: str = "Открыть поездки") -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=self.link.url))]])

    async def send(self, user_id: int, text: str, button: bool = True) -> bool:
        for _ in range(2):
            try:
                await self.bot.send_message(user_id, text, reply_markup=self.app_button() if button else None)
                await asyncio.sleep(0.05)
                return True
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except TelegramAPIError as e:
                log.warning("send to %s failed: %s", user_id, e)
                return False
        return False

    async def send_bill(self, user_id: int, text: str, line_id: int, pay_url: str | None) -> bool:
        rows = []
        if pay_url:
            rows.append([InlineKeyboardButton(text="💳 Оплатить", url=pay_url)])
        rows.append([InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"paid:claim:{line_id}")])
        rows.append([InlineKeyboardButton(text="Открыть поездки", web_app=WebAppInfo(url=self.link.url))])
        try:
            await self.bot.send_message(user_id, text, parse_mode="HTML",
                                        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
            await asyncio.sleep(0.05)
            return True
        except TelegramAPIError as e:
            log.warning("bill to %s failed: %s", user_id, e)
            if pay_url:  # кривая ссылка водителя не должна ломать счёт
                return await self.send_bill(user_id, text, line_id, None)
            return False

    async def ask_paid_confirm(self, driver_id: int, text: str, line_id: int) -> bool:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Деньги пришли", callback_data=f"paid:ok:{line_id}"),
            InlineKeyboardButton(text="❌ Не пришли", callback_data=f"paid:no:{line_id}"),
        ]])
        try:
            await self.bot.send_message(driver_id, text, reply_markup=kb)
            return True
        except TelegramAPIError as e:
            log.warning("paid confirm to %s failed: %s", driver_id, e)
            return False

    async def send_document(self, user_id: int, data: bytes, filename: str, caption: str) -> bool:
        try:
            await self.bot.send_document(user_id, BufferedInputFile(data, filename), caption=caption)
            return True
        except TelegramAPIError as e:
            log.warning("document to %s failed: %s", user_id, e)
            return False


def driver_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=BTN_DEPART), KeyboardButton(text=BTN_FINISH)],
                                         [KeyboardButton(text=BTN_WHO)]],
                               resize_keyboard=True, is_persistent=True)


def build_router(db: DB, svc: Service, notifier: BotNotifier) -> Router:
    r = Router()

    async def welcome(message: Message, user: dict):
        kb = driver_keyboard() if user["is_driver"] else ReplyKeyboardRemove()
        role = "водитель" if user["is_driver"] else "пассажир"
        if user["is_admin"]:
            role += ", админ"
        await message.answer(f"Привет, {user['name']}! Это «Шумахеры» 🏁 Ты — {role}.", reply_markup=kb)
        hint = ("Кнопка «🚗 Выехал» внизу — одно нажатие, и все получат уведомление. "
                "Время выезда, пассажиров и расчёт — в приложении." if user["is_driver"]
                else "Бронируй место, смотри, кто едет, и свои поездки — в приложении.")
        await message.answer(hint, reply_markup=notifier.app_button("🚗 Открыть поездки"))

    @r.message(CommandStart())
    async def start(message: Message):
        tg = message.from_user
        is_admin = tg.id in config.ADMIN_IDS
        existing = db.user(tg.id)
        user = db.upsert_user(tg.id, display_name(tg.model_dump()), tg.username, is_admin=is_admin)
        if user["status"] == "active":
            return await welcome(message, user)
        if user["status"] == "blocked":
            return await message.answer("Доступ закрыт.")
        await message.answer("Это «Шумахеры» 🏁 Заявка отправлена админу — как только он пустит, придёт сообщение.")
        if existing and existing["status"] == "pending":
            return  # уже спрашивали
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Пустить", callback_data=f"acc:ok:{tg.id}"),
            InlineKeyboardButton(text="🚗 Как водителя", callback_data=f"acc:drv:{tg.id}"),
            InlineKeyboardButton(text="❌ Нет", callback_data=f"acc:no:{tg.id}"),
        ]])
        uname = f" (@{tg.username})" if tg.username else ""
        for admin in db.all("SELECT id FROM users WHERE is_admin = 1 AND status = 'active'"):
            try:
                await message.bot.send_message(admin["id"], f"🙋 Просится к Шумахерам: {user['name']}{uname}",
                                               reply_markup=kb)
            except TelegramAPIError:
                pass

    @r.callback_query(F.data.startswith("acc:"))
    async def access(cb: CallbackQuery):
        admin = db.user(cb.from_user.id)
        if not admin or cb.from_user.id not in config.ADMIN_IDS:
            return await cb.answer("Только для админа", show_alert=True)
        _, action, uid = cb.data.split(":")
        uid = int(uid)
        user = db.user(uid)
        if not user:
            return await cb.answer("Не найден")
        if action == "no":
            db.run("UPDATE users SET status = 'blocked' WHERE id = ?", uid)
            await cb.message.edit_text(f"❌ {user['name']} — отказано")
            return await cb.answer()
        if action == "drv":
            db.run("UPDATE users SET is_driver = 1 WHERE id = ?", uid)
            db.ensure_driver_settings(uid)
        db.run("UPDATE users SET status = 'active' WHERE id = ?", uid)
        user = db.user(uid)
        await cb.message.edit_text(f"✅ {user['name']} — доступ открыт" + (" (водитель)" if user["is_driver"] else ""))
        await cb.answer()
        try:
            await cb.bot.send_message(uid, "🎉 Доступ открыт!",
                                      reply_markup=driver_keyboard() if user["is_driver"] else None)
            await notifier.send(uid, "Жми кнопку, чтобы забронировать место 👇")
        except TelegramAPIError:
            pass

    def bill_line(line_id: int) -> dict | None:
        return db.one("SELECT l.*, s.driver_id, s.date_from, s.date_to FROM settlement_lines l "
                      "JOIN settlements s ON s.id = l.settlement_id WHERE l.id = ?", line_id)

    @r.callback_query(F.data.startswith("paid:"))
    async def paid(cb: CallbackQuery):
        _, action, line_id = cb.data.split(":")
        line = bill_line(int(line_id))
        if not line:
            return await cb.answer("Счёт не найден", show_alert=True)
        if action == "claim":
            if line["user_id"] != cb.from_user.id:
                return await cb.answer("Это не твой счёт", show_alert=True)
            if line["paid"]:
                return await cb.answer("Уже отмечено как оплачено 👍", show_alert=True)
            me = db.user(cb.from_user.id)
            await svc.claim_paid(me, {"line_id": line["id"]})
            await cb.message.edit_reply_markup(reply_markup=None)
            await cb.message.answer("✅ Отмечено как оплачено. Водитель видит это в приложении.")
            return await cb.answer()
        if line["driver_id"] != cb.from_user.id:
            return await cb.answer("Это может только водитель", show_alert=True)
        ok = action == "ok"
        await svc.confirm_paid(svc.bill_line(line["id"]), ok)
        await cb.message.edit_text(cb.message.text + ("\n✅ Подтверждено" if ok else "\n❌ Не подтверждено"))
        await cb.answer()

    def active(message: Message) -> dict | None:
        u = db.user(message.from_user.id)
        return u if u and u["status"] == "active" else None

    @r.message(F.text == BTN_DEPART)
    async def depart(message: Message):
        user = active(message)
        if not user or not user["is_driver"]:
            return await message.answer("Эта кнопка только для водителей.")
        direction = "to" if now().hour < SPLIT_HOUR else "back"
        trip = db.get_or_create_trip(user["id"], today().isoformat(), direction)
        if trip["status"] == "departed":
            return await message.answer(f"Уже отмечено: {direction_label(direction).lower()}. Хорошей дороги!")
        res = await svc.mark_departed(trip)
        n = len(db.passengers(trip["id"]))
        await message.answer(f"✅ Выехал {direction_label(direction).lower()}. Пассажиров: {n}. "
                             f"Уведомления получили: {res['notified']}. Хорошей дороги!\n\n"
                             + ("" if not svc.tracking(user["id"]) else "📍 Трансляция геопозиции идёт — пассажиры видят машину, Telegram можно сворачивать."
                                if svc.tg_live(user["id"]) else "📍 " + LIVE_HOWTO),
                             reply_markup=notifier.app_button("🗺 Открыть карту" if svc.tracking(user["id"]) else "🚗 Открыть поездки"))

    @r.message(F.text == BTN_FINISH)
    async def finish(message: Message):
        user = active(message)
        if not user or not user["is_driver"]:
            return await message.answer("Эта кнопка только для водителей.")
        trip = db.one("SELECT * FROM trips WHERE driver_id = ? AND status = 'departed' AND finished_at IS NULL "
                      "ORDER BY departed_at DESC LIMIT 1", user["id"])
        if not trip:
            return await message.answer("Сейчас нет поездки в пути. Сначала «🚗 Выехал».")
        res = await svc.finish_trip(trip)
        await message.answer(f"🏁 Поездка завершена ({direction_label(trip['direction']).lower()}). "
                             f"Сообщение получили: {res['notified']}."
                             + ("\nГеолокация больше не показывается. Если включал трансляцию — её можно остановить в чате."
                                if svc.tracking(user["id"]) else ""))

    async def take_location(message: Message):
        user = active(message)
        loc = message.location
        if not user or not user["is_driver"] or not loc:
            return
        first = not message.edit_date
        if not svc.tracking(user["id"]):
            if first:
                await message.answer("Отслеживание для тебя выключено — геопозицию не сохраняю.")
            return
        if loc.live_period:
            start = int(message.date.timestamp())
            until = 2**31 - 1 if loc.live_period >= FOREVER else start + loc.live_period
            svc.note_live(user["id"], until)
        try:
            # координаты берём только когда водитель «В пути»; иначе save_location откажет, и точка пропадёт
            svc.save_location(user["id"], loc.latitude, loc.longitude, loc.horizontal_accuracy, loc.heading)
            if first:
                await message.answer("📍 Пассажиры видят машину на карте. Telegram можно сворачивать.")
        except ApiError:
            if first and loc.live_period:
                await message.answer("📍 Трансляция включена. Пассажиры увидят машину только когда ты «В пути» — "
                                     "после «🚗 Выехал» и до «🏁 Приехали». В остальное время координаты не сохраняю.")
            elif first:
                await message.answer("Это разовая точка. Нужна «Трансляция геопозиции»:\n" + LIVE_HOWTO)

    @r.message(Command("geo"))
    async def geo(message: Message):
        user = active(message)
        if not user or not user["is_driver"]:
            return await message.answer("Это для водителей.")
        if not svc.tracking(user["id"]):
            return await message.answer("Отслеживание для тебя выключено — ничего включать не нужно.")
        state = "✅ Сейчас трансляция включена." if svc.tg_live(user["id"]) else "⚪️ Сейчас трансляция выключена."
        await message.answer(f"{state}\n\n{LIVE_HOWTO}")

    r.message.register(take_location, F.location)
    r.edited_message.register(take_location, F.location)

    @r.message(F.text == BTN_WHO)
    @r.message(Command("who"))
    async def who(message: Message):
        user = active(message)
        if not user or not user["is_driver"]:
            return await message.answer("Эта команда для водителей.")
        lines = []
        for d in (today(), add_days(today(), 1)):
            for direction in config.DIRECTIONS:
                trip = db.find_trip(user["id"], d.isoformat(), direction)
                if not trip:
                    continue
                pas = db.passengers(trip["id"])
                status = {"departed": " ✅ уехал", "cancelled": " ⛔ отменена"}.get(trip["status"], "")
                time_ = f" в {trip['depart_time']}" if trip["depart_time"] else ""
                lines.append(f"<b>{fmt_day_word(d)}, {direction_label(direction).lower()}{time_}</b>{status} "
                             f"— {len(pas)}/{trip['seats']}")
                lines += [f"   • {p['name']}" for p in pas] or ["   никого"]
        await message.answer("\n".join(lines) or "Пока никто не записался.", parse_mode="HTML")

    @r.message(Command("app"))
    @r.message()
    async def fallback(message: Message):
        user = active(message)
        if not user:
            return await message.answer("Напиши /start, чтобы запросить доступ.")
        await message.answer("Всё в приложении 👇", reply_markup=notifier.app_button())

    return r


async def set_menu_button(bot: Bot, link: AppLink):
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Поездки", web_app=WebAppInfo(url=link.url)))
        log.info("Mini App URL: %s", link.url)
    except TelegramAPIError as e:
        log.error("Не удалось поставить кнопку меню: %s", e)


def build_dispatcher(db: DB, svc: Service, notifier: BotNotifier) -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(build_router(db, svc, notifier))
    return dp
