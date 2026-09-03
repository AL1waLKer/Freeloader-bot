import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from config import STAR_PACKS, STAR_PER_DOWNLOAD, SUB_PLANS, WELCOME_STARS, is_admin
from database.downloads import clear_all_pending, count_pending_downloads
from database.subscriptions import activate_sub, count_active_subs, list_active_subs
from database.topups import get_total_stars_income
from database.users import (
    count_users,
    count_users_today,
    get_user,
    set_balance,
    update_balance,
)
from i18n import t
from keyboards.inline import admin_panel_inline, back_only_keyboard

router = Router()
logger = logging.getLogger(__name__)


def _parse_admin_args(text: str) -> tuple[int, int] | None:
    parts = text.split()
    if len(parts) != 3:
        return None
    if not parts[1].lstrip("-").isdigit() or not parts[2].lstrip("-").isdigit():
        return None
    return int(parts[1]), int(parts[2])


@router.message(Command("addbalance"))
async def cmd_addbalance(message: Message, bot: Bot) -> None:
    if not is_admin(message.from_user.id):
        return

    parsed = _parse_admin_args(message.text or "")
    if not parsed:
        await message.answer("Format: /addbalance <chat_id> <⭐>")
        return

    chat_id, stars = parsed
    user = await get_user(chat_id)
    if not user:
        await message.answer("Foydalanuvchi topilmadi.")
        return

    new_balance = await update_balance(
        chat_id, stars, reason="admin_manual", admin_id=message.from_user.id
    )
    await message.answer(f"✅ Yangi balans: {new_balance:,} ⭐")

    try:
        await bot.send_message(
            chat_id,
            t("balance_changed_add", user["language"], change=f"{stars:+d}", balance=new_balance),
        )
    except Exception as e:
        logger.error("Notify addbalance: %s", e)


@router.message(Command("setbalance"))
async def cmd_setbalance(message: Message, bot: Bot) -> None:
    if not is_admin(message.from_user.id):
        return

    parsed = _parse_admin_args(message.text or "")
    if not parsed:
        await message.answer("Format: /setbalance <chat_id> <⭐>")
        return

    chat_id, stars = parsed
    user = await get_user(chat_id)
    if not user:
        await message.answer("Foydalanuvchi topilmadi.")
        return

    new_balance = await set_balance(
        chat_id, stars, reason="admin_manual", admin_id=message.from_user.id
    )
    await message.answer(f"✅ Balans o'rnatildi: {new_balance:,} ⭐")

    try:
        await bot.send_message(
            chat_id, t("balance_changed_set", user["language"], balance=new_balance)
        )
    except Exception as e:
        logger.error("Notify setbalance: %s", e)


@router.message(Command("checkbalance"))
async def cmd_checkbalance(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Format: /checkbalance <chat_id>")
        return

    chat_id = int(parts[1])
    user = await get_user(chat_id)
    if not user:
        await message.answer("Foydalanuvchi topilmadi.")
        return

    welcome = "Ha" if user.get("welcome_bonus_granted") else "Yo'q"
    await message.answer(
        f"👤 {user['full_name']} (@{user['username'] or '—'})\n"
        f"⭐ Balans: {user['balance']:,}\n"
        f"🎁 Bepul bonus olgan: {welcome}\n"
        f"🌐 Til: {user['language']}"
    )


@router.message(Command("setsub"))
async def cmd_setsub(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in SUB_PLANS:
        plans = " / ".join(SUB_PLANS)
        await message.answer(f"Format: /setsub <chat_id> <{plans}>")
        return
    chat_id = int(parts[1])
    key = parts[2]
    name, _price, days, limit = SUB_PLANS[key]
    if not await get_user(chat_id):
        await message.answer("Foydalanuvchi topilmadi.")
        return
    expires_at = await activate_sub(chat_id, key, days, limit)
    await message.answer(f"✅ {chat_id} ga '{name}' obuna berildi. Tugaydi: {expires_at[:16]}")


@router.message(Command("subs"))
async def cmd_subs(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    subs = await list_active_subs()
    if not subs:
        await message.answer("Faol obuna yo'q.")
        return
    lines = ["📅 Faol obunalar:\n"]
    for s in subs:
        name = SUB_PLANS.get(s["plan"], (s["plan"],))[0]
        lines.append(
            f"• {s['chat_id']} — {name}, {s['used_today']}/{s['daily_limit']}/kun, "
            f"tugaydi {s['expires_at'][:16]}"
        )
    await message.answer("\n".join(lines))


async def build_stats_text() -> str:
    total_users = await count_users()
    today_users = await count_users_today()
    pending_downloads = await count_pending_downloads()
    stars_income = await get_total_stars_income()
    active_subs = await count_active_subs()

    return (
        f"📊 Statistika\n\n"
        f"👥 Jami foydalanuvchilar: {total_users}\n"
        f"🆕 Bugungi yangilar: {today_users}\n"
        f"⭐ Jami tushum (Stars): {stars_income:,}\n"
        f"📅 Faol obunalar: {active_subs}\n"
        f"📥 Qo'lda kutilayotgan yuklashlar: {pending_downloads}\n"
        f"⏱ O'rtacha javob vaqti: 5–15 daqiqa\n\n"
        f"📌 Narxlar:\n"
        f"• Yuklab olish: {STAR_PER_DOWNLOAD} ⭐\n"
        f"• Yangi user bonus: {WELCOME_STARS} ⭐\n"
        f"• Paketlar: " + ", ".join(f"{p}→{c}" for p, c in STAR_PACKS) + "\n"
        f"• Planlar: "
        + ", ".join(f"{n} {pr}⭐" for n, pr, _d, _l in SUB_PLANS.values())
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(await build_stats_text())


@router.callback_query(F.data == "admin:stats")
async def cb_stats(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    lang = "uz"
    try:
        await callback.message.edit_text(
            await build_stats_text(), reply_markup=back_only_keyboard("admin:panel", lang)
        )
    except Exception:
        await callback.message.answer(await build_stats_text())
    await callback.answer()


@router.callback_query(F.data == "admin:panel")
async def cb_admin_panel(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    lang = "uz"
    try:
        await callback.message.edit_text(
            t("admin_panel_text", lang), reply_markup=admin_panel_inline(lang)
        )
    except Exception:
        await callback.message.answer(
            t("admin_panel_text", lang), reply_markup=admin_panel_inline(lang)
        )
    await callback.answer()


@router.message(Command("clearpending"))
async def cmd_clearpending(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    count = await clear_all_pending()
    await message.answer(f"🧹 Kutilayotgan yuklashlar tozalandi: {count} ta o'chirildi.")
