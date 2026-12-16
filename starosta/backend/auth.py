"""Проверка подписи Telegram Mini App (initData).

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
Без валидной подписи от нашего бота API ничего не отдаёт — поэтому открыть
приложение можно только из Telegram и только тем, кого админ пустил.
"""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

MAX_AGE = 7 * 24 * 3600


def validate_init_data(init_data: str, bot_token: str, max_age: int = MAX_AGE) -> dict | None:
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        return None
    try:
        if time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        user = json.loads(pairs["user"])
    except (KeyError, ValueError):
        return None
    if not isinstance(user, dict) or "id" not in user:
        return None
    return user


def sign_init_data(user: dict, bot_token: str, auth_date: int | None = None) -> str:
    """Для тестов: собрать initData так же, как это делает Telegram."""
    from urllib.parse import urlencode
    pairs = {"auth_date": str(auth_date or int(time.time())), "user": json.dumps(user, ensure_ascii=False)}
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def display_name(user: dict) -> str:
    name = " ".join(x for x in [user.get("first_name"), user.get("last_name")] if x).strip()
    return name or user.get("username") or str(user["id"])
