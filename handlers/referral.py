import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import Message

from config import REFERRAL_JOIN_BONUS, REFERRAL_PURCHASE_PERCENT
from database.users import count_referrals, get_user, sum_referral_earned
from i18n import t

router = Router()
logger = logging.getLogger(__name__)

_bot_username: str | None = None


async def _username(bot: Bot) -> str:
    global _bot_username
    if _bot_username is None:
        me = await bot.get_me()
        _bot_username = me.username
    return _bot_username


async def send_referral_info(message: Message, user: dict) -> None:
    lang = user["language"]
    chat_id = user["chat_id"]
    link = f"https://t.me/{await _username(message.bot)}?start=ref_{chat_id}"
    invited = await count_referrals(chat_id)
    earned = await sum_referral_earned(chat_id)
    await message.answer(
        t(
            "referral_info",
            lang,
            link=link,
            invited=invited,
            earned=earned,
            join_bonus=REFERRAL_JOIN_BONUS,
            percent=REFERRAL_PURCHASE_PERCENT,
        ),
        disable_web_page_preview=True,
    )


@router.message(Command("ref"))
async def cmd_ref(message: Message) -> None:
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer(t("choose_language", "uz"))
        return
    await send_referral_info(message, user)
