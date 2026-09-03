"""Runtime-da o'zgartiriladigan sozlamalar (token, karta, hamyon).

Xotiradagi cache + kv_config jadvali. `.env` (config.py) qiymatlari — fallback.
Admin bot buyruqlari (`/token`, `/setcard`, ...) yangilaydi; server qayta
deploy qilinmaydi. main.py da `await runtime_config.load()` bir marta chaqiriladi.
"""

from __future__ import annotations

import base64
import binascii
import json

from config import DOWNORA_SESSION_TOKEN
from database import app_config  # noqa: F401  (kelajakda kerak bo'lishi mumkin)

# kv_config kaliti -> .env fallback
_FALLBACK = {
    "downora_session_token": DOWNORA_SESSION_TOKEN,
}

_cache: dict[str, str] = {}


async def load() -> None:
    _cache.clear()
    _cache.update(await app_config.all_values())


def get(key: str, default: str | None = None) -> str:
    val = _cache.get(key)
    if val:
        return val
    if default is not None:
        return default
    return _FALLBACK.get(key, "") or ""


async def set_(key: str, value: str) -> None:
    value = value.strip()
    _cache[key] = value
    await app_config.set_value(key, value)


async def unset(key: str) -> None:
    _cache.pop(key, None)
    await app_config.delete_value(key)


# --- JWT yordamchi (imzo tekshirilmaydi, faqat 'exp' ni ko'rish uchun) ---

def jwt_payload(token: str) -> dict | None:
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return json.loads(base64.urlsafe_b64decode(part))
    except (IndexError, ValueError, binascii.Error, TypeError):
        return None
