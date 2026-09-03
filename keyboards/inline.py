from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from config import ADMIN_USERNAME, STAR_PACKS, SUB_PLANS
from i18n import t


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang:uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
            ],
            [InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en")],
        ]
    )


def main_reply_keyboard(lang: str, is_admin_user: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [
            KeyboardButton(text=t("btn_balance", lang)),
            KeyboardButton(text=t("btn_help", lang)),
        ],
        [
            KeyboardButton(text=t("btn_referral", lang)),
            KeyboardButton(text=t("btn_language", lang)),
        ],
    ]
    if is_admin_user:
        keyboard.append([KeyboardButton(text=t("btn_admin_panel", lang))])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def _back(cb: str, lang: str) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=t("btn_back", lang), callback_data=cb)]


def admin_panel_inline(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📊 Statistika", callback_data="admin:stats")],
            [InlineKeyboardButton(text="📢 Post yuborish", callback_data="admin:post")],
        ]
    )


def back_only_keyboard(cb: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[_back(cb, lang)])


def topup_inline(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("btn_topup", lang), callback_data="topup:start")]
        ]
    )


def topup_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Stars paketlari + tarif planlar."""
    rows: list[list[InlineKeyboardButton]] = []
    for i, (pay, credited) in enumerate(STAR_PACKS):
        bonus = f"  (+{credited - pay})" if credited > pay else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"⭐ {pay} → {credited} ⭐{bonus}",
                    callback_data=f"buy:pack:{i}",
                )
            ]
        )
    for key, (name, price, days, limit) in SUB_PLANS.items():
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📅 {name} — {price} ⭐  ({limit}/{t('per_day', lang)})",
                    callback_data=f"buy:sub:{key}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=t("btn_contact_admin", lang),
                url=f"https://t.me/{ADMIN_USERNAME}",
            )
        ]
    )
    rows.append(_back("topup:back", lang))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def contact_admin_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_contact_admin", lang),
                    url=f"https://t.me/{ADMIN_USERNAME}",
                )
            ]
        ]
    )


def broadcast_confirm_keyboard(lang: str = "uz") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_send_post", lang),
                    callback_data="broadcast:send",
                ),
                InlineKeyboardButton(
                    text=t("btn_cancel_post", lang),
                    callback_data="broadcast:cancel",
                ),
            ]
        ]
    )
