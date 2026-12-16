"""Бот: вход по приглашению, кнопка журнала, файлы Excel, загрузка списка группы из таблицы."""
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp,
                           Message, WebAppInfo)

from api import Notifier
from auth import display_name
from journal import Journal, JournalError, MONTHS, today

log = logging.getLogger("bot")


class Link:
    url = ""  # публичный адрес приложения, известен после запуска Funnel


class BotNotifier(Notifier):
    def __init__(self, bot: Bot):
        self.bot = bot

    async def send_document(self, user_id, data, filename, caption):
        try:
            await self.bot.send_document(user_id, BufferedInputFile(data, filename), caption=caption)
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("Не отправил файл %s: %s", user_id, e)
            return False


def open_button(link: Link) -> InlineKeyboardMarkup | None:
    if not link.url:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть журнал", web_app=WebAppInfo(url=link.url))]])


async def set_menu_button(bot: Bot, link: Link) -> None:
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Журнал", web_app=WebAppInfo(url=link.url)))
    except Exception as e:  # noqa: BLE001
        log.warning("Кнопка меню не обновилась: %s", e)


def build_dispatcher(j: Journal, notifier: Notifier, link: Link) -> Dispatcher:
    r = Router()

    def user_dict(m: Message) -> tuple[dict, str]:
        u = m.from_user
        d = {"id": u.id, "first_name": u.first_name, "last_name": u.last_name, "username": u.username}
        return d, display_name(d)

    @r.message(CommandStart())
    async def start(m: Message, command: CommandObject):
        user, name = user_dict(m)
        arg = (command.args or "").strip()
        if arg.startswith("inv_"):
            res = j.redeem_invite(arg[4:], user, name)
            if res in ("used", "expired", "invalid"):
                text = {"used": "Это приглашение уже использовали.",
                        "expired": "Срок приглашения закончился.",
                        "invalid": "Приглашение не найдено."}[res]
                return await m.answer(text + " Попроси новую ссылку у владельца журнала.")
            if res == "ok":
                await m.answer("Готово, доступ к журналу открыт.")
        if not j.has_access(user["id"]):
            return await m.answer("Это журнал пропусков группы. Доступ — только по приглашению: "
                                  "попроси ссылку у владельца журнала.")
        j.touch(user, name)
        await m.answer(f"Журнал пропусков группы №{j.group()}.\n\n"
                       "Отмечай отсутствующих в приложении — кнопка ниже или «Журнал» слева от поля ввода. "
                       "Таблицы Excel за месяц: команда /excel.\n\n"
                       "Список группы можно загрузить, прислав сюда ведомость .xlsx — возьму ФИО из неё.",
                       reply_markup=open_button(link))

    @r.message(Command("excel"))
    async def excel(m: Message):
        if not j.has_access(m.from_user.id):
            return
        d = today()
        for kind in ("color", "final"):
            try:
                data, filename = j.export(d.year, d.month, kind)
            except JournalError as e:
                return await m.answer(str(e))
            await m.answer_document(BufferedInputFile(data, filename),
                                    caption=f"{MONTHS[d.month - 1]}: " + ("рабочая" if kind == "color" else "итоговая"))

    @r.message(F.document)
    async def upload(m: Message, bot: Bot):
        if not j.has_access(m.from_user.id):
            return
        doc = m.document
        if not (doc.file_name or "").lower().endswith(".xlsx"):
            return await m.answer("Пришли таблицу в формате .xlsx — возьму из неё список группы.")
        if (doc.file_size or 0) > 5 * 1024 * 1024:
            return await m.answer("Файл слишком большой.")
        buf = await bot.download(doc)
        try:
            names = j.import_xlsx(buf.read())
        except JournalError as e:
            return await m.answer(str(e))
        added = j.add_students(names)
        await m.answer(f"В файле {len(names)} человек, добавил новых: {added}. "
                       f"Сейчас в списке группы {len(j.students())}.", reply_markup=open_button(link))

    @r.message(F.text)
    async def other(m: Message):
        if j.has_access(m.from_user.id):
            await m.answer("Журнал — по кнопке ниже.", reply_markup=open_button(link))

    dp = Dispatcher()
    dp.include_router(r)
    return dp
