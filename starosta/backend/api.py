"""HTTP API мини-приложения. Каждый запрос подписан Telegram (initData) — без этого ответа нет."""
import logging

from aiohttp import web

import config
from auth import display_name, validate_init_data
from journal import Journal, JournalError, parse_date, parse_month, parse_sheet, today

log = logging.getLogger("api")


class Notifier:
    """Отправка файлов в чат. В тестах и локально — заглушка."""
    bot_username = ""

    async def send_document(self, user_id: int, data: bytes, filename: str, caption: str) -> bool:
        return True


def _user(request: web.Request) -> dict | None:
    if config.DEV_MODE and request.headers.get("X-Dev-User"):
        uid = int(request.headers["X-Dev-User"])
        return {"id": uid, "first_name": f"Dev {uid}"}
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("tma "):
        return None
    return validate_init_data(auth[4:], config.BOT_TOKEN)


def create_app(journal: Journal, notifier: Notifier) -> web.Application:
    j = journal

    @web.middleware
    async def guard(request: web.Request, handler):
        if not request.path.startswith("/api/") or request.path == "/api/bot":
            return await handler(request)
        user = _user(request)
        if not user:
            return web.json_response({"error": "Открой журнал из Telegram"}, status=401)
        if not j.has_access(user["id"]):
            return web.json_response({"error": "Нет доступа", "id": user["id"]}, status=403)
        name = display_name(user)
        j.touch(user, name)
        request["me"] = {"id": user["id"], "name": name, "admin": j.is_admin(user["id"])}
        try:
            return await handler(request)
        except JournalError as e:
            return web.json_response({"error": str(e)}, status=e.status)
        except (ValueError, TypeError, KeyError) as e:
            log.warning("%s %s: %r", request.method, request.path, e)
            return web.json_response({"error": "Неверные данные"}, status=400)

    async def body(request) -> dict:
        try:
            data = await request.json()
        except ValueError:
            raise JournalError("Неверные данные") from None
        if not isinstance(data, dict):
            raise JournalError("Неверные данные")
        return data

    ok = lambda **extra: web.json_response({"ok": True, **extra})  # noqa: E731

    async def bot_info(_):
        return web.json_response({"bot": notifier.bot_username})

    async def me(request):
        return web.json_response({**request["me"], "group": j.group(), "today": today().isoformat(),
                                  "bot": notifier.bot_username, "reasons": j.reasons(),
                                  "students": len(j.students())})

    async def day(request):
        d = parse_date(request.query.get("date") or today().isoformat())
        sheet = parse_sheet(request.query.get("sheet"))
        return web.json_response({**j.day(sheet, d), "week": j.week(sheet, d)})

    async def day_hours(request):
        b = await body(request)
        return ok(hours=j.set_day_hours(parse_sheet(b.get("sheet")), parse_date(b.get("date")), b.get("hours")))

    async def mark(request):
        j.set_mark(request["me"]["id"], await body(request))
        return ok()

    async def unmark(request):
        b = await body(request)
        j.clear_mark(parse_sheet(b.get("sheet")), b.get("student_id"), parse_date(b.get("date")))
        return ok()

    async def month(request):
        return web.json_response(j.month(parse_sheet(request.query.get("sheet")), *parse_month(request.query.get("month") or today().isoformat()[:7])))

    async def export(request):
        b = await body(request)
        kind = b.get("kind")
        if kind not in ("color", "final"):
            raise JournalError("Неизвестный формат")
        year, m = parse_month(b.get("month"))
        data, filename = j.export(year, m, kind)
        caption = ("Рабочая таблица: цвет — причина, комментарии в примечаниях" if kind == "color"
                   else "Итоговая ведомость")
        if not await notifier.send_document(request["me"]["id"], data, filename, caption):
            raise JournalError("Не получилось отправить файл. Напиши боту /start и попробуй ещё раз")
        return ok(filename=filename)

    async def students(request):
        return web.json_response({"students": j.students(), "group": j.group()})

    async def students_add(request):
        return ok(added=j.add_students((await body(request)).get("names", "")))

    async def students_rename(request):
        b = await body(request)
        j.rename_student(b.get("id"), b.get("name"))
        return ok()

    async def students_remove(request):
        j.remove_student((await body(request)).get("id"))
        return ok()

    async def group(request):
        j.set_group((await body(request)).get("group"))
        return ok()

    async def access(request):
        if not request["me"]["admin"]:
            raise JournalError("Только владелец журнала", 403)
        return web.json_response(j.access())

    async def invite(request):
        code = j.create_invite(request["me"]["id"])
        return ok(code=code, link=f"https://t.me/{notifier.bot_username}?start=inv_{code}",
                  days=config.INVITE_DAYS)

    async def access_remove(request):
        j.remove_member(request["me"]["id"], int((await body(request)).get("user_id", 0)))
        return ok()

    async def invite_revoke(request):
        j.revoke_invite(request["me"]["id"], str((await body(request)).get("code", "")))
        return ok()

    app = web.Application(middlewares=[guard], client_max_size=256 * 1024)
    app.router.add_get("/api/bot", bot_info)
    app.router.add_get("/api/me", me)
    app.router.add_get("/api/day", day)
    app.router.add_post("/api/day/hours", day_hours)
    app.router.add_post("/api/mark", mark)
    app.router.add_post("/api/mark/clear", unmark)
    app.router.add_get("/api/month", month)
    app.router.add_post("/api/export", export)
    app.router.add_get("/api/students", students)
    app.router.add_post("/api/students/add", students_add)
    app.router.add_post("/api/students/rename", students_rename)
    app.router.add_post("/api/students/remove", students_remove)
    app.router.add_post("/api/group", group)
    app.router.add_get("/api/access", access)
    app.router.add_post("/api/access/invite", invite)
    app.router.add_post("/api/access/remove", access_remove)
    app.router.add_post("/api/access/revoke", invite_revoke)

    web_dir = config.WEB_DIR
    if web_dir.exists():
        async def index(_):
            return web.FileResponse(web_dir / "index.html", headers={"Cache-Control": "no-cache"})

        def static(name):
            async def handler(_):
                return web.FileResponse(web_dir / name, headers={"Cache-Control": "no-cache"})
            return handler
        app.router.add_get("/", index)
        for f in web_dir.iterdir():
            if f.is_file() and f.suffix in (".js", ".css", ".svg", ".png"):
                app.router.add_get("/" + f.name, static(f.name))
    return app
