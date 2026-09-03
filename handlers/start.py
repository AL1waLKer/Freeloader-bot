import logging
import re

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from config import (
    REFERRAL_JOIN_BONUS,
    REFERRAL_PURCHASE_PERCENT,
    STAR_PER_DOWNLOAD,
    WELCOME_STARS,
    is_admin,
)
from database.users import (
    create_user,
    get_user,
    update_balance,
    update_user_language,
    update_user_profile,
)
from i18n import t
from keyboards.inline import (
    admin_panel_inline,
    contact_admin_keyboard,
    language_keyboard,
    main_reply_keyboard,
)
from utils.payment_info import payment_contact_context

router = Router()
logger = logging.getLogger(__name__)

# /start ref_<id> orqali kelgan, hali til tanlamagan foydalanuvchilar
_pending_ref: dict[int, int] = {}


async def get_lang(chat_id: int) -> str:
    user = await get_user(chat_id)
    return user["language"] if user else "uz"


def _parse_ref(args: str | None) -> int | None:
    if not args:
        return None
    m = re.fullmatch(r"ref_?(\d{5,20})", args.strip())
    return int(m.group(1)) if m else None


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject) -> None:
    user = await get_user(message.from_user.id)
    if not user:
        ref_id = _parse_ref(command.args)
        if ref_id and ref_id != message.from_user.id:
            _pending_ref[message.from_user.id] = ref_id
        await message.answer(
            t("choose_language", "uz"),
            reply_markup=language_keyboard(),
        )
        return

    lang = user["language"]
    await update_user_profile(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
    )
    await message.answer(
        t("welcome", lang, name=message.from_user.full_name or "User"),
        reply_markup=main_reply_keyboard(lang, is_admin(message.from_user.id)),
    )


@router.callback_query(F.data.startswith("lang:"))
async def set_language(callback: CallbackQuery, bot: Bot) -> None:
    lang = callback.data.split(":")[1]
    user = await get_user(callback.from_user.id)

    if not user:
        ref_id = _pending_ref.pop(callback.from_user.id, None)
        referrer = await get_user(ref_id) if ref_id else None
        if not referrer:
            ref_id = None

        await create_user(
            callback.from_user.id,
            callback.from_user.username,
            callback.from_user.full_name,
            lang,
            referred_by=ref_id,
        )
        welcome_extra = t(
            "welcome_bonus",
            lang,
            credits=WELCOME_STARS,
        )

        if ref_id:
            ref_balance = await update_balance(
                ref_id, REFERRAL_JOIN_BONUS, reason="referral_join"
            )
            try:
                await bot.send_message(
                    ref_id,
                    t(
                        "referral_joined",
                        referrer["language"],
                        bonus=REFERRAL_JOIN_BONUS,
                        name=callback.from_user.full_name or "—",
                        balance=ref_balance,
                    ),
                )
            except Exception as e:
                logger.error("Notify referrer %s: %s", ref_id, e)
    else:
        await update_user_language(callback.from_user.id, lang)
        welcome_extra = ""

    await callback.message.edit_text(t("language_set", lang))
    welcome_msg = t("welcome", lang, name=callback.from_user.full_name or "User")
    if welcome_extra:
        welcome_msg += f"\n\n{welcome_extra}"
    await bot.send_message(
        callback.from_user.id,
        welcome_msg,
        reply_markup=main_reply_keyboard(lang, is_admin(callback.from_user.id)),
    )
    await callback.answer()


@router.message(Command("language"))
async def cmd_language(message: Message) -> None:
    lang = await get_lang(message.from_user.id)
    await message.answer(t("choose_language", lang), reply_markup=language_keyboard())


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    lang = await get_lang(message.from_user.id)
    await message.answer(
        t(
            "help_text",
            lang,
            welcome_stars=WELCOME_STARS,
            star_price=STAR_PER_DOWNLOAD,
            ref_join=REFERRAL_JOIN_BONUS,
            ref_pct=REFERRAL_PURCHASE_PERCENT,
            **payment_contact_context(),
        ),
        reply_markup=contact_admin_keyboard(lang),
    )


def _match_btn(key: str, lang: str, text: str | None) -> bool:
    if not text:
        return False
    for l in ("uz", "ru", "en"):
        if text == t(key, l):
            return True
    return text == t(key, lang)


async def show_admin_panel(message: Message, lang: str) -> None:
    await message.answer(
        t("admin_panel_text", lang),
        reply_markup=admin_panel_inline(lang),
    )


@router.message(F.text)
async def reply_menu(message: Message) -> None:
    user = await get_user(message.from_user.id)
    admin = is_admin(message.from_user.id)
    if not user:
        if admin:
            # Admin uchun avtomatik profil (til tanlashsiz)
            user = await create_user(
                message.from_user.id,
                message.from_user.username,
                message.from_user.full_name,
                "uz",
            )
        else:
            await message.answer(
                t("choose_language", "uz"), reply_markup=language_keyboard()
            )
            return

    lang = user["language"]
    text = message.text

    if admin and _match_btn("btn_admin_panel", lang, text):
        await show_admin_panel(message, lang)
        return

    if _match_btn("btn_balance", lang, text):
        from handlers.balance import send_balance_info

        await send_balance_info(message, user)
        return

    if _match_btn("btn_help", lang, text):
        await cmd_help(message)
        return

    if _match_btn("btn_language", lang, text):
        await cmd_language(message)
        return

    if _match_btn("btn_referral", lang, text):
        from handlers.referral import send_referral_info

        await send_referral_info(message, user)
        return

    if re.search(r"https?://", text or ""):
        from handlers.downloads import process_download_link

        await process_download_link(message, user)
