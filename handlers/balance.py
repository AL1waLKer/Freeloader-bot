from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import FREE_DOWNLOADS_PER_USER, SUB_PLANS, WELCOME_STARS
from database.subscriptions import _today, get_active_sub
from database.users import get_user
from i18n import t
from keyboards.inline import topup_inline

router = Router()


async def build_balance_text(chat_id: int, user: dict) -> str:
    lang = user["language"]
    text = t("balance_info", lang, balance=user["balance"], welcome_credits=WELCOME_STARS)
    free_left = max(FREE_DOWNLOADS_PER_USER - (user.get("free_used") or 0), 0)
    if free_left:
        text += "\n\n" + t("free_left", lang, count=free_left)

    sub = await get_active_sub(chat_id)
    if sub:
        name = SUB_PLANS.get(sub["plan"], (sub["plan"],))[0]
        used = sub["used_today"] if sub["used_date"] == _today() else 0
        text += "\n\n" + t(
            "sub_status",
            lang,
            name=name,
            used=used,
            limit=sub["daily_limit"],
            until=sub["expires_at"][:16],
        )
    return text


async def send_balance_info(message: Message, user: dict) -> None:
    text = await build_balance_text(message.from_user.id, user)
    await message.answer(text, reply_markup=topup_inline(user["language"]))


@router.message(Command("balance"))
async def cmd_balance(message: Message) -> None:
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer(t("choose_language", "uz"))
        return
    await send_balance_info(message, user)
