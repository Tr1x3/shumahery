"""python -m pytest tests  (из папки backend)"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["BOT_TOKEN"] = "123:TEST"
os.environ["ADMIN_IDS"] = "1"

import config  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from api import Notifier, Service, create_app  # noqa: E402
from auth import sign_init_data, validate_init_data  # noqa: E402
from calc import calc_fuel, calc_per_day  # noqa: E402
from db import DB  # noqa: E402
from fmt import add_days, today  # noqa: E402

config.BOT_TOKEN = "123:TEST"


def P(name, uid=None):
    return {"key": f"u{uid}" if uid else "g:" + name, "user_id": uid, "name": name}


# ------------------------------------------------------------------ calc
def test_arsen_example():
    # ты-2, паша-2, милана-2, ваня-1 и я-2 = 9 поездок, 13.5/9 = 1.5
    legs = [
        {"date": "2026-12-14", "direction": "to", "passengers": [P("Я", 1), P("Паша", 2), P("Милана", 3), P("Ваня", 4)]},
        {"date": "2026-12-14", "direction": "back", "passengers": [P("Я", 1), P("Паша", 2), P("Милана", 3)]},
    ]
    r = calc_per_day(legs, 1350, True)
    got = {p["name"]: p["cents"] for p in r["people"]}
    assert got == {"Я": 300, "Паша": 300, "Милана": 300, "Ваня": 150}
    assert r["driver_cents"] == 300
    assert r["total_cents"] == 1350


def test_arsen_week_sums_days():
    legs = []
    for day in ["2026-12-14", "2026-12-15"]:
        legs.append({"date": day, "direction": "to", "passengers": [P("A", 1), P("B", 2)]})
    r = calc_per_day(legs, 1350, True)  # каждый день: 3 единицы, по 4,50
    assert {p["name"]: p["cents"] for p in r["people"]} == {"A": 900, "B": 900}
    assert r["total_cents"] == 2700 and r["driver_cents"] == 900


LESHA_JS = r"""
function calculate(legs, distance, rate, price, driverPays) {
  const nameKey = name => name.trim().replace(/\s+/g, ' ').normalize('NFC').toLocaleLowerCase('ru');
  const scaled = value => BigInt(Math.round(value * 1000));
  const total = Number((scaled(distance) * scaled(rate) * scaled(price) + 500000000n) / 1000000000n);
  const people = new Map();
  let driverCents = 0;
  for (const [index, leg] of legs.entries()) {
    const legCents = Math.floor(total / legs.length) + Number(index < total % legs.length);
    if (!leg.names.length) { driverCents += legCents; continue; }
    const payers = leg.names.length + Number(driverPays);
    const share = Math.floor(legCents / payers);
    const remainder = legCents % payers;
    if (driverPays) driverCents += share + Number(leg.names.length < remainder);
    for (const [position, name] of leg.names.entries()) {
      const key = nameKey(name);
      const person = people.get(key) || { name, cents: 0 };
      person.cents += share + Number(position < remainder);
      people.set(key, person);
    }
  }
  return { total, people: Object.fromEntries([...people.values()].map(p => [p.name, p.cents])), driverCents };
}
const a = JSON.parse(process.argv[2]);
console.log(JSON.stringify(calculate(a.legs, a.d, a.r, a.p, a.dp)));
"""


@pytest.mark.parametrize("dp", [False, True])
def test_fuel_matches_lesha_app(dp, tmp_path):
    names = [["Паша", "Милана", "Ваня"], ["Паша", "Милана"], [], ["Ваня"], ["Паша", "Милана", "Ваня", "Андрей"]]
    days = ["2026-12-14", "2026-12-14", "2026-12-15", "2026-12-15", "2026-12-16"]
    dirs = ["to", "back", "to", "back", "to"]
    legs = [{"date": d, "direction": dr, "passengers": [P(n) for n in ns]} for d, dr, ns in zip(days, dirs, names)]
    r = calc_fuel(legs, "251,7", "6,8", "2,47", dp)
    js = tmp_path / "l.js"
    js.write_text(LESHA_JS, encoding="utf-8")
    arg = json.dumps({"legs": [{"names": ns} for ns in names], "d": 251.7, "r": 6.8, "p": 2.47, "dp": dp})
    out = json.loads(subprocess.check_output(["node", str(js), arg], encoding="utf-8"))
    assert r["total_cents"] == out["total"]
    assert r["driver_cents"] == out["driverCents"]
    assert {p["name"]: p["cents"] for p in r["people"]} == out["people"]
    assert sum(p["cents"] for p in r["people"]) + r["driver_cents"] == r["total_cents"]


def test_fuel_rejects_bad_input():
    with pytest.raises(ValueError):
        calc_fuel([{"date": "2026-12-14", "direction": "to", "passengers": []}], "", "6", "2")


# ------------------------------------------------------------------ auth
def test_init_data_signature():
    data = sign_init_data({"id": 5, "first_name": "Паша"}, "123:TEST")
    assert validate_init_data(data, "123:TEST")["id"] == 5
    assert validate_init_data(data, "999:OTHER") is None
    assert validate_init_data(data.replace("5", "6", 1), "123:TEST") is None


# ------------------------------------------------------------------ api flow
class FakeNotifier(Notifier):
    def __init__(self):
        self.msgs, self.docs, self.bills = [], [], []

    async def send(self, user_id, text, button=True):
        self.msgs.append((user_id, text))
        return True

    async def send_document(self, user_id, data, filename, caption):
        assert data.startswith(b"%PDF")
        self.docs.append((user_id, filename, len(data)))
        return True

    async def send_bill(self, user_id, text, line_id, pay_url):
        self.bills.append((user_id, text, line_id, pay_url))
        return True

    async def ask_paid_confirm(self, driver_id, text, line_id):
        self.msgs.append((driver_id, text))
        return True


def next_workday(start, n=1):
    d = add_days(start, n)
    return d


@pytest.fixture
async def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WORK_DAYS", [0, 1, 2, 3, 4, 5, 6])
    db = DB(str(tmp_path / "t.db"))
    n = FakeNotifier()
    client = TestClient(TestServer(create_app(db, n)))
    await client.start_server()
    db.upsert_user(1, "Админ", None, is_admin=True)
    for uid, name in [(10, "Арсен"), (11, "Лёша"), (20, "Паша"), (21, "Милана"), (22, "Ваня")]:
        db.upsert_user(uid, name, None, status="active")
    db.upsert_user(30, "Чужой", None)  # pending
    for d in (10, 11):
        db.run("UPDATE users SET is_driver = 1 WHERE id = ?", d)
        db.ensure_driver_settings(d)
    db.run("UPDATE driver_settings SET mode='fuel' WHERE user_id = 11")

    async def call(uid, path, body=None, expect=200):
        headers = {"Authorization": "tma " + sign_init_data({"id": uid, "first_name": "x"}, "123:TEST")}
        r = await (client.post(path, json=body, headers=headers) if body is not None else client.get(path, headers=headers))
        data = await r.json()
        assert r.status == expect, data
        return data

    yield db, n, call
    await client.close()


async def test_access_control(env):
    db, n, call = env
    await call(30, "/api/me", expect=403)  # не одобрен
    await call(999, "/api/me", expect=403)  # незнакомец
    me = await call(20, "/api/me")
    assert me["user"]["name"] == "Паша"
    assert me["users"] == []  # пассажир не видит список всех


async def test_booking_rules_and_admin_ahead(env):
    db, n, call = env
    t = today()
    far = add_days(t, 3).isoformat()
    tomorrow = add_days(t, 1).isoformat()
    # пассажир не может на 3 дня вперёд, админ может
    r = await call(20, "/api/book", {"driver_id": 10, "date": far, "direction": "to"}, expect=400)
    assert "Бронь открывается" in r["error"]
    await call(1, "/api/book", {"driver_id": 10, "date": far, "direction": "to"})
    sch = await call(20, f"/api/schedule?date={far}")
    arsen = next(x for x in sch["directions"][0]["trips"] if x["driver_id"] == 10)
    assert [p["name"] for p in arsen["passengers"]] == ["Админ"]

    # завтра можно; двойная бронь на то же направление — нет
    await call(20, "/api/book", {"driver_id": 10, "date": tomorrow, "direction": "to"})
    r = await call(20, "/api/book", {"driver_id": 11, "date": tomorrow, "direction": "to"}, expect=400)
    assert "уже записан" in r["error"]
    # водитель получил уведомление
    assert any(uid == 10 and "Паша" in txt for uid, txt in n.msgs)

    # места кончаются
    await call(10, "/api/trip/seats", {"date": tomorrow, "direction": "back", "seats": 1})
    await call(21, "/api/book", {"driver_id": 10, "date": tomorrow, "direction": "back"})
    r = await call(22, "/api/book", {"driver_id": 10, "date": tomorrow, "direction": "back"}, expect=400)
    assert r["error"] == "Мест нет"

    # пассажир не может выкинуть другого, водитель — может
    sch = await call(10, f"/api/schedule?date={tomorrow}")
    trip = next(x for x in sch["directions"][1]["trips"] if x["driver_id"] == 10)
    bid = trip["passengers"][0]["booking_id"]
    await call(22, "/api/unbook", {"booking_id": bid}, expect=403)
    await call(10, "/api/unbook", {"booking_id": bid})
    assert any(uid == 21 and "убрал" in txt for uid, txt in n.msgs)

    # Лёша не может управлять поездкой Арсена
    await call(11, "/api/trip/time", {"driver_id": 10, "date": tomorrow, "direction": "to", "time": "7:30"}, expect=403)


async def test_time_broadcast_and_depart(env):
    db, n, call = env
    d = today().isoformat()
    await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    n.msgs.clear()
    r = await call(10, "/api/trip/time", {"date": d, "direction": "to", "time": "7:40"})
    assert r["notified"] == 5  # все активные (6), кроме водителя
    assert any(uid == 20 and "07:40" in txt and "Ты в списке" in txt for uid, txt in n.msgs)
    n.msgs.clear()
    await call(10, "/api/trip/depart", {"date": d, "direction": "to"})
    assert any(uid == 20 and "выходи" in txt for uid, txt in n.msgs)
    r = await call(21, "/api/book", {"driver_id": 10, "date": d, "direction": "to"}, expect=400)
    assert "уехала" in r["error"]


async def test_week_settlement_both_modes(env):
    db, n, call = env
    t = today()
    days = [add_days(t, -i).isoformat() for i in (3, 2)]
    for d in days:
        for direction in ("to", "back"):
            trip = db.get_or_create_trip(10, d, direction)
            for uid in (20, 21):
                db.run("INSERT INTO bookings (trip_id, user_id, booked_by, created_at) VALUES (?,?,?,0)", trip["id"], uid, uid)
            db.run("UPDATE trips SET status='departed' WHERE id=?", trip["id"])
    # непроставленная поездка
    trip = db.get_or_create_trip(10, add_days(t, -1).isoformat(), "to")
    db.run("INSERT INTO bookings (trip_id, user_id, booked_by, created_at) VALUES (?,?,?,0)", trip["id"], 22, 22)

    await call(10, "/api/driver/settings", {"pay_how": "БНБ → ЕРИП", "pay_number": "375290000000",
                                           "pay_url": "https://bank.example/pay?sum={amount}"})
    body = {"from": days[0], "to": t.isoformat(), "params": {"daily_cost": "13,5", "driver_counts_self": True}}
    prev = await call(10, "/api/driver/calc", body)
    assert prev["unconfirmed"] == 1
    # день: 2 поездки × (2 пассажира + водитель) = 6 единиц, по 2,25; каждый 2 поездки/день → 4,50 × 2 дня
    assert {p["name"]: p["cents"] for p in prev["people"]} == {"Паша": 900, "Милана": 900}

    # водитель отмечает пропущенную поездку — Ваня попадает в расчёт
    await call(10, "/api/trip/confirm", {"trip_id": trip["id"], "happened": True})
    res = await call(10, "/api/driver/send", body)
    assert res["sent"] == 3
    assert n.docs and n.docs[-1][0] == 10
    pasha_bill = next(b for b in n.bills if b[0] == 20)
    assert "375290000000" in pasha_bill[1] and "<code>" in pasha_bill[1]
    assert pasha_bill[3] == "https://bank.example/pay?sum=9.00"

    cab = await call(20, f"/api/cabinet?from={days[0]}&to={t.isoformat()}")
    assert cab["bills"][0]["cents"] == 900 and cab["bills"][0]["pay_number"] == "375290000000"
    line_id = cab["bills"][0]["id"]
    # водитель видит, кто оплатил: пока никто
    pm = (await call(10, f"/api/cabinet?from={days[0]}&to={t.isoformat()}"))["my_car"]["payments"]
    assert pm["paid"] == 0 and pm["claimed"] == 0 and len(pm["lines"]) == 3
    # Паша нажал «Я оплатил» — сразу оплачено, водителю короткое сообщение без кнопок
    await call(21, "/api/bill/claim", {"line_id": line_id}, expect=400)  # чужой счёт
    await call(20, "/api/bill/claim", {"line_id": line_id})
    assert any(uid == 10 and "Паша оплатил" in txt for uid, txt in n.msgs)
    cab = await call(20, f"/api/cabinet?from={days[0]}&to={t.isoformat()}")
    assert cab["bills"][0]["paid"] == 1
    pm = (await call(10, f"/api/cabinet?from={days[0]}&to={t.isoformat()}"))["my_car"]["payments"]
    assert pm["paid"] == 1 and next(x for x in pm["lines"] if x["name"] == "Паша")["paid"] == 1

    # «топливный» водитель
    trip = db.get_or_create_trip(11, days[0], "to")
    db.run("INSERT INTO bookings (trip_id, user_id, booked_by, created_at) VALUES (?,?,?,0)", trip["id"], 22, 22)
    db.run("UPDATE trips SET status='departed' WHERE id=?", trip["id"])
    prev = await call(11, "/api/driver/calc", {"from": days[0], "to": days[0],
                                               "params": {"distance": "40", "rate": "7", "price": "2,5"}})
    assert prev["total_cents"] == 700 and prev["people"][0]["cents"] == 700
    await call(11, "/api/driver/pdf", {"from": days[0], "to": days[0], "params": {"distance": "40", "rate": "7", "price": "2,5"}})


async def test_admin_approves(env):
    db, n, call = env
    await call(20, "/api/admin/users", expect=403)
    users = await call(1, "/api/admin/users")
    assert users["users"][0]["status"] == "pending"
    await call(1, "/api/admin/user", {"id": 30, "status": "active", "is_driver": True})
    assert db.user(30)["status"] == "active" and db.user(30)["is_driver"] == 1
    assert any(uid == 30 for uid, _ in n.msgs)


async def test_only_config_admin(env):
    db, n, call = env
    far = add_days(today(), 3).isoformat()
    # водитель не бронирует себе наперёд — только админ
    r = await call(10, "/api/book", {"driver_id": 11, "date": far, "direction": "to"}, expect=400)
    assert "Бронь открывается" in r["error"]
    # права админа из приложения не выдать
    r = await call(1, "/api/admin/user", {"id": 20, "is_admin": True}, expect=400)
    assert "настройках сервера" in r["error"]
    await call(20, "/api/admin/users", expect=403)
    # даже если в базе кто-то стал админом — сервер это не признаёт
    db.run("UPDATE users SET is_admin = 1 WHERE id = 20")
    await call(20, "/api/admin/users", expect=403)
    # админу нельзя закрыть доступ
    await call(1, "/api/admin/user", {"id": 1, "status": "blocked"}, expect=400)


async def test_driver_week_template(env):
    db, n, call = env
    tomorrow = add_days(today(), 1)
    if tomorrow.weekday() not in config.WORK_DAYS:
        pytest.skip("завтра выходной")
    wd, d = tomorrow.weekday(), tomorrow.isoformat()
    # пассажиру график недоступен
    await call(20, "/api/driver/week", expect=403)
    # Арсен по умолчанию ездит всегда, время не задано
    wk = await call(10, "/api/driver/week")
    day = next(x for x in wk["days"] if x["weekday"] == wd)
    assert day["slots"]["to"] == {"active": True, "time": None}

    # обычно в этот день утром едет в 7:45, обратно не едет
    await call(10, "/api/driver/week", {"weekday": wd, "direction": "to", "active": True, "time": "7:45"})
    await call(10, "/api/driver/week", {"weekday": wd, "direction": "back", "active": False})
    sch = await call(20, f"/api/schedule?date={d}")
    to = next(x for x in sch["directions"][0]["trips"] if x["driver_id"] == 10)
    back = next(x for x in sch["directions"][1]["trips"] if x["driver_id"] == 10)
    assert to["time"] == "07:45" and to["status"] == "open"
    assert back["status"] == "cancelled"
    r = await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "back"}, expect=400)
    assert "не едет" in r["error"]

    # бронь создаёт поездку уже со временем из графика
    await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    assert db.find_trip(10, d, "to")["depart_time"] == "07:45"
    # поездку с людьми смена графика не трогает
    r = await call(10, "/api/driver/week", {"weekday": wd, "direction": "to", "active": False})
    assert r["kept"] == 1 and db.find_trip(10, d, "to")["status"] == "open"

    # в отдельный день водитель может всё же поехать
    await call(10, "/api/trip/reopen", {"date": d, "direction": "back"})
    await call(21, "/api/book", {"driver_id": 10, "date": d, "direction": "back"})

    await call(10, "/api/driver/week", {"weekday": 9, "direction": "to"}, expect=400)
    await call(10, "/api/driver/week", {"weekday": wd, "direction": "to", "time": "25:00"}, expect=400)


async def test_finish_and_live_location(env):
    db, n, call = env
    d = today().isoformat()
    await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    # до «Выехал» геолокацию не принимаем
    r = await call(10, "/api/trip/location", {"lat": 53.9, "lon": 27.56}, expect=409)
    assert "только во время поездки" in r["error"]
    r = await call(10, "/api/trip/depart", {"date": d, "direction": "to"})
    tid = r["trip_id"]
    await call(10, "/api/trip/location", {"trip_id": tid, "lat": 53.9, "lon": 27.56, "accuracy": 8})
    await call(10, "/api/trip/location", {"lat": 999, "lon": 0}, expect=400)
    # видит пассажир этой машины и админ, но не тот, кто в ней не едет
    loc = await call(20, f"/api/trip/location?trip_id={tid}")
    assert loc["live"] and loc["location"]["lat"] == 53.9
    await call(1, f"/api/trip/location?trip_id={tid}")
    await call(21, f"/api/trip/location?trip_id={tid}", expect=403)
    sch = await call(20, f"/api/schedule?date={d}")
    t = next(x for x in sch["directions"][0]["trips"] if x["driver_id"] == 10)
    assert t["live"] and not t["finished"] and t["price_cents"]
    # чужой водитель завершить не может; свой — может, координаты стираются
    await call(11, "/api/trip/finish", {"driver_id": 10, "date": d, "direction": "to"}, expect=403)
    r = await call(10, "/api/trip/finish", {"date": d, "direction": "to"})
    assert r["notified"] == 1 and any(uid == 20 and "приехали" in txt for uid, txt in n.msgs)
    assert db.one("SELECT * FROM trip_location WHERE trip_id = ?", tid) is None
    loc = await call(20, f"/api/trip/location?trip_id={tid}")
    assert not loc["live"] and loc["location"] is None
    await call(10, "/api/trip/location", {"trip_id": tid, "lat": 53.9, "lon": 27.56}, expect=409)
    await call(10, "/api/trip/finish", {"date": d, "direction": "to"}, expect=400)
    # завершённая поездка считается
    assert db.find_trip(10, d, "to")["status"] == "departed"


async def test_driver_cabinet_shows_own_car(env):
    db, n, call = env
    d = today().isoformat()
    await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    await call(21, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    await call(10, "/api/trip/depart", {"date": d, "direction": "to"})
    cab = await call(10, f"/api/cabinet?from={d}&to={d}")
    car = cab["my_car"]
    assert car["done"] == 1 and len(car["trips"]) == 1
    # 13,50 на 3 доли (2 пассажира + водитель): по 4,50
    people = {p["name"]: p["cents"] for p in car["result"]["people"]}
    assert set(people.values()) == {450} and car["result"]["driver_cents"] == 450
    # у пассажира блока машины нет
    assert "my_car" not in await call(20, f"/api/cabinet?from={d}&to={d}")


async def test_telegram_live_location_only_in_trip(env):
    """Трансляция из Telegram: точки берём только «в пути», вне поездки ничего не хранится."""
    import datetime as dt
    from types import SimpleNamespace
    import bot as botmod
    db, n, call = env
    svc = Service(db, n)
    router = botmod.build_router(db, svc, SimpleNamespace(app_button=lambda *a: None))
    take = next(h.callback for h in router.edited_message.handlers if h.callback.__name__ == "take_location")
    answers = []

    def msg(lat, edit=True, period=botmod.FOREVER):
        async def answer(text, **_):
            answers.append(text)
        return SimpleNamespace(from_user=SimpleNamespace(id=10), edit_date=1 if edit else None,
                               date=dt.datetime.now(dt.timezone.utc), answer=answer,
                               location=SimpleNamespace(latitude=lat, longitude=27.5, horizontal_accuracy=5,
                                                        heading=90, live_period=period))

    d = today().isoformat()
    # водитель включил трансляцию дома — координат нет, но факт трансляции запомнен
    await take(msg(53.1, edit=False))
    assert svc.tg_live(10) and "не сохраняю" in answers[-1]
    assert db.one("SELECT COUNT(*) AS c FROM trip_location")["c"] == 0
    # выехал — следующая точка из фона попадает на карту
    await call(20, "/api/book", {"driver_id": 10, "date": d, "direction": "to"})
    r = await call(10, "/api/trip/depart", {"date": d, "direction": "to"})
    await take(msg(53.2))
    loc = await call(20, f"/api/trip/location?trip_id={r['trip_id']}")
    assert loc["location"]["lat"] == 53.2
    sch = await call(10, f"/api/schedule?date={d}")
    assert next(x for x in sch["directions"][0]["trips"] if x["driver_id"] == 10)["tg_live"] is True
    # приехал — точки снова отбрасываются
    await call(10, "/api/trip/finish", {"date": d, "direction": "to"})
    await take(msg(53.3))
    assert db.one("SELECT COUNT(*) AS c FROM trip_location")["c"] == 0


async def test_admin_full_access_and_tracking_off(tmp_path):
    class N(Notifier):
        def __init__(self):
            self.msgs, self.docs = [], []

        async def send(self, user_id, text, button=True):
            self.msgs.append((user_id, text))
            return True

        async def send_document(self, user_id, data, filename, caption):
            self.docs.append(user_id)
            return True

        async def send_bill(self, user_id, text, line_id, pay_url):
            return True

    db = DB(str(tmp_path / "adm.db"))
    db.upsert_user(1, "Админ", None, is_admin=True)
    for uid, name in ((10, "Арсен"), (11, "Алексей"), (20, "Паша")):
        db.upsert_user(uid, name, None, status="active")
    for uid in (10, 11):
        db.run("UPDATE users SET is_driver = 1 WHERE id = ?", uid)
        db.ensure_driver_settings(uid)
    # обновление старой базы: колонки ещё нет — Алексею отслеживание выключается, Арсену нет
    db.run("ALTER TABLE driver_settings DROP COLUMN tracking")
    db._migrate()
    assert {d["id"]: d["tracking"] for d in db.drivers()} == {10: 1, 11: 0}
    n = N()
    svc = Service(db, n)
    admin, arsen, pasha = ({**db.user(i), "is_admin": int(i == 1)} for i in (1, 10, 20))
    t = today().isoformat()
    past = add_days(today(), -1)
    while past.weekday() not in config.WORK_DAYS:
        past = add_days(past, -1)
    past = past.isoformat()
    trip = lambda drv, d=t: {"driver_id": drv, "date": d, "direction": "to"}  # noqa: E731

    # админ выезжает и завершает за водителя, водитель об этом узнаёт
    await svc.book(admin, {**trip(10), "user_id": 20})
    await svc.depart(admin, trip(10))
    assert any(u == 10 and "ты выехал" in x for u, x in n.msgs)
    with pytest.raises(Exception):
        await svc.depart(pasha, trip(11))
    # прошедшая поездка другого дня не закрывает ту, что сейчас в пути
    await svc.book(admin, {**trip(10, past), "user_id": 20})
    await svc.book(admin, {**trip(10, past), "user_id": 1})  # и себя задним числом
    await svc.confirm(admin, {**trip(10, past), "happened": True})
    assert db.find_trip(10, t, "to")["finished_at"] is None
    assert db.find_trip(10, past, "to")["finished_at"]
    b = next(p for p in db.passengers(db.find_trip(10, past, "to")["id"]) if p["user_id"] == 1)
    await svc.unbook(admin, {"booking_id": b["booking_id"]})
    await svc.finish(admin, trip(10))
    assert db.find_trip(10, t, "to")["finished_at"]
    await svc.cancel(admin, trip(11))
    await svc.reopen(admin, trip(11))
    assert db.find_trip(11, t, "to")["status"] == "open"

    # расчёт, график и настройки любого водителя — админу можно, другим нельзя
    svc.save_settings(admin, {"driver_id": 10, "car": "Синий Passat"})
    assert db.ensure_driver_settings(10)["car"] == "Синий Passat"
    assert svc.driver_overview(admin, {"driver_id": "10"})["settings"]["user_id"] == 10
    for who in (arsen, pasha):
        with pytest.raises(Exception):
            svc.save_settings(who, {"driver_id": 11, "car": "x"})
        with pytest.raises(Exception):
            svc.driver_overview(who, {"driver_id": "11"})
    res = await svc.calc_send(admin, {"driver_id": 10, "from": past, "to": t, "params": {}})
    assert sorted(n.docs) == [1, 10] and db.one("SELECT driver_id FROM settlements")["driver_id"] == 10
    line = db.one("SELECT id FROM settlement_lines WHERE settlement_id = ? AND user_id = 20", res["settlement_id"])
    await svc.set_paid(admin, {"line_id": line["id"], "paid": True})
    assert svc.bill_line(line["id"])["paid"] == 1

    # у Алексея отслеживания нет: ни карты, ни сохранённых координат
    await svc.depart(admin, trip(11))
    view = next(x for x in svc.schedule(admin, today())["directions"][0]["trips"] if x["driver_id"] == 11)
    assert view["status"] == "departed" and view["live"] is False and view["tracking"] is False
    with pytest.raises(Exception):
        svc.save_location(11, 53.9, 27.5)
    await svc.admin_update(admin, {"id": 11, "tracking": True})
    assert svc.save_location(11, 53.9, 27.5)["ok"]
    await svc.admin_update(admin, {"id": 11, "tracking": False})
    assert db.one("SELECT COUNT(*) c FROM trip_location")["c"] == 0
