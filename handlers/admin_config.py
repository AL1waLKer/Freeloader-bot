"""Admin uchun runtime sozlamalar: downora tokeni, karta, TON hamyon.

Hammasi kv_config jadvaliga yoziladi — server qayta deploy qilinmaydi.
"""

import logging
import time
from datetime import datetime, timezone

import runtime_config
from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from config import is_admin

router = Router()
logger = logging.getLogger(__name__)


def _mask(secret: str) -> str:
    if not secret:
        return "— (o'rnatilmagan)"
    if len(secret) <= 24:
        return secret[:4] + "…" + secret[-2:]
    return f"{secret[:12]}…{secret[-6:]} ({len(secret)} belgi)"


def _token_status(token: str) -> str:
    if not token:
        return "Token: — o'rnatilmagan"
    payload = runtime_config.jwt_payload(token)
    line = f"Token: {_mask(token)}"
    if payload and "exp" in payload:
        exp = int(payload["exp"])
        left = exp - int(time.time())
        when = datetime.fromtimestamp(exp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if left <= 0:
            line += f"\n⏰ Muddati TUGAGAN ({when}) — hoziroq /token bilan almashtiring"
        else:
            days = left // 86400
            hrs = (left % 86400) // 3600
            line += (
                f"\n⏰ Amal qiladi: {when}  (~{days} kun {hrs} soat qoldi)"
                f"\n🔁 Shu vaqtdan oldin /token <yangi> bilan almashtiring. "
                f"Bot 48/24/6 soat qolganda o'zi eslatadi."
            )
    if payload and payload.get("email"):
        line += f"\n👤 {payload['email']}"
    return line


@router.message(Command("token"))
async def cmd_token(message: Message, command: CommandObject) -> None:
    if not is_admin(message.from_user.id):
        return

    raw = (command.args or "").strip()

    if not raw:
        await message.answer(
            "Downora sessiya tokeni.\n\n"
            f"{_token_status(runtime_config.get('downora_session_token'))}\n\n"
            "Yangilash:  /token <token>\n"
            "(«Authorization: Bearer …» ni to'liq tashlasangiz ham bo'ladi)\n"
            "Bekor qilish (.env ga qaytish):  /token reset"
        )
        return

    if raw.lower() == "reset":
        await runtime_config.unset("downora_session_token")
        await message.answer(
            "♻️ Token override o'chirildi. Endi .env dagi DOWNORA_SESSION_TOKEN ishlatiladi.\n\n"
            + _token_status(runtime_config.get("downora_session_token"))
        )
        return

    # "Authorization: Bearer xxx" yoki "Bearer xxx" ni tozalash
    for prefix in ("authorization:", "bearer"):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix):].strip()
    raw = raw.strip().strip('"').strip("'")

    if raw.count(".") != 2 or len(raw) < 40:
        await message.answer("❌ Bu JWT tokenga o'xshamadi. Qaytadan tekshirib yuboring.")
        return

    await runtime_config.set_("downora_session_token", raw)
    await message.answer("✅ Token saqlandi.\n\n" + _token_status(raw))
    # Xavfsizlik uchun tokenli xabarni o'chirishga urinamiz
    try:
        await message.delete()
    except Exception:
        pass


@router.message(Command("config"))
async def cmd_config(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "⚙️ Joriy sozlamalar\n\n"
        f"{_token_status(runtime_config.get('downora_session_token'))}\n\n"
        "Buyruqlar: /token · /stats · /setsub · /subs · /addbalance · /clearpending · /post"
    )
