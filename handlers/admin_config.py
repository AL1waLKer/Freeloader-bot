"""Admin uchun Downora sozlamalari: bepul akkauntlar puli va pullik API holati.

Bepul akkauntlar (sessiya tokenlari) free_tokens jadvalida — server qayta deploy qilinmaydi.
  /tokens            — ro'yxat va holat
  /addtoken <token>  — bepul akkaunt qo'shish (/token <token> ham ishlaydi)
  /deltoken <id>     — o'chirish
  /tokens reset      — "bugungi limit tugagan" belgilarini tozalash
"""

import logging
import time
from datetime import datetime, timezone

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from config import DOWNORA_API_KEY, DOWNORA_BASE_URL, is_admin
from database import free_tokens

router = Router()
logger = logging.getLogger(__name__)


def _mask(secret: str) -> str:
    if not secret:
        return "— (o'rnatilmagan)"
    if len(secret) <= 24:
        return secret[:4] + "…" + secret[-2:]
    return f"{secret[:8]}…{secret[-4:]}"


def _clean_token(raw: str) -> str:
    """«Authorization: Bearer xxx» yoki «Bearer xxx» ni tozalaydi."""
    raw = raw.strip()
    for prefix in ("authorization:", "bearer"):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix):].strip()
    return raw.strip().strip('"').strip("'")


def _exp_text(token: str) -> str:
    exp = free_tokens.token_exp(token)
    if exp is None:
        return "muddati noma'lum"
    left = exp - int(time.time())
    when = datetime.fromtimestamp(exp, tz=timezone.utc).strftime("%m-%d %H:%M UTC")
    if left <= 0:
        return f"⏰ muddati TUGAGAN ({when})"
    return f"⏰ {when} gacha (~{left // 86400} kun {(left % 86400) // 3600} soat)"


async def pool_status_text() -> str:
    rows = await free_tokens.list_all()
    available_ids = {r["id"] for r in await free_tokens.available()}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    lines = [
        "💳 Pullik API (pul to'laganlar uchun): "
        + (f"✅ ulangan ({_mask(DOWNORA_API_KEY)}, {DOWNORA_BASE_URL})" if DOWNORA_API_KEY
           else "❌ DOWNORA_API_KEY yo'q — pullilar ham bepul akkauntlardan foydalanmoqda"),
        "",
        f"🎁 Bepul akkauntlar: {len(available_ids)} ta tayyor / {len(rows)} ta jami",
    ]
    if not rows:
        lines.append("— hali yo'q. /addtoken <token> bilan qo'shing.")
    for r in rows:
        used_today = r["uses_today"] if r["used_date"] == today else 0
        if r["status"] == "dead":
            state = f"🔴 ishlamaydi ({r['last_error']})"
        elif r["id"] in available_ids:
            state = "🟢 tayyor"
        elif r["exhausted_until"]:
            state = f"🟡 limit tugagan, {r['exhausted_until'][:16]} UTC da tiklanadi"
        else:
            state = "🔴 token muddati o'tgan"
        lines.append(
            f"\n#{r['id']} {r['label'] or '—'}\n"
            f"   {state}\n"
            f"   bugun: {used_today} · jami: {r['uses_total']} · {_exp_text(r['token'])}"
        )
    return "\n".join(lines)


_HELP = (
    "\n\nBuyruqlar:\n"
    "/addtoken <token> — bepul akkaunt qo'shish\n"
    "/deltoken <id> — o'chirish\n"
    "/tokens reset — limit belgilarini tozalash\n\n"
    "Token olish: downora.app → Google bilan kirish → DevTools → Network → "
    "download so'rovi → Authorization: Bearer …"
)


async def _add_token(message: Message, raw: str) -> None:
    token = _clean_token(raw)
    if token.count(".") != 2 or len(token) < 40:
        await message.answer("❌ Bu JWT tokenga o'xshamadi. Qaytadan tekshirib yuboring.")
        return
    exp = free_tokens.token_exp(token)
    if exp is not None and exp <= int(time.time()):
        await message.answer("❌ Bu tokenning muddati allaqachon tugagan.")
        return

    token_id, is_new = await free_tokens.add(token)
    label = free_tokens.token_label(token) or "—"
    await message.answer(
        (f"✅ Bepul akkaunt #{token_id} qo'shildi" if is_new
         else f"♻️ Akkaunt #{token_id} allaqachon bor edi — qayta faollashtirildi")
        + f" ({label}).\n{_exp_text(token)}"
    )
    # Xavfsizlik uchun tokenli xabarni o'chiramiz
    try:
        await message.delete()
    except Exception:
        pass


@router.message(Command("tokens"))
async def cmd_tokens(message: Message, command: CommandObject) -> None:
    if not is_admin(message.from_user.id):
        return
    if (command.args or "").strip().lower() == "reset":
        n = await free_tokens.reset_exhausted()
        await message.answer(f"♻️ {n} ta akkauntning limit belgisi tozalandi.")
        return
    await message.answer(await pool_status_text() + _HELP)


@router.message(Command("addtoken"))
async def cmd_addtoken(message: Message, command: CommandObject) -> None:
    if not is_admin(message.from_user.id):
        return
    raw = (command.args or "").strip()
    if not raw:
        await message.answer("Foydalanish: /addtoken <token>" + _HELP)
        return
    await _add_token(message, raw)


@router.message(Command("token"))
async def cmd_token(message: Message, command: CommandObject) -> None:
    """Eski buyruq: argumentsiz — holat, token bilan — pulga qo'shadi."""
    if not is_admin(message.from_user.id):
        return
    raw = (command.args or "").strip()
    if not raw:
        await message.answer(await pool_status_text() + _HELP)
        return
    await _add_token(message, raw)


@router.message(Command("deltoken"))
async def cmd_deltoken(message: Message, command: CommandObject) -> None:
    if not is_admin(message.from_user.id):
        return
    arg = (command.args or "").strip().lstrip("#")
    if not arg.isdigit():
        await message.answer("Foydalanish: /deltoken <id>  (id — /tokens ro'yxatidagi raqam)")
        return
    if await free_tokens.remove(int(arg)):
        await message.answer(f"🗑 Akkaunt #{arg} o'chirildi.")
    else:
        await message.answer(f"❌ #{arg} topilmadi.")


@router.message(Command("config"))
async def cmd_config(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "⚙️ Joriy sozlamalar\n\n"
        + await pool_status_text()
        + "\n\nBuyruqlar: /tokens · /addtoken · /deltoken · /stats · /setsub · /subs · "
        "/addbalance · /clearpending · /post"
    )
